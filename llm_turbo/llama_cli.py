from __future__ import annotations

# Adapted from KingManiya/ComfyUI-LLM-text-processor (GPL-3.0).
# Modified for Elvax LLM Turbo on 2026-09-24.

import os
from contextlib import ExitStack
import re
import signal
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import comfy.model_management

from .llama_binary import ensure_llama_cli_paths, binary_environment, clear_binary_cache


PROMPT_ECHO_END = "... (truncated)"
PROMPT_PADDING = " " * 501
PERF_RE = re.compile(r"\[\s*Prompt:\s*[^|\]]+\|\s*Generation:\s*[^\]]+\]")
MMPROJ_EMBEDDING_MISMATCH_RE = re.compile(
    r"mismatch between text model \(n_embd = (?P<model>\d+)\) and mmproj \(n_embd = (?P<mmproj>\d+)\)",
    flags=re.IGNORECASE,
)
START_THINKING = "[Start thinking]"
END_THINKING = "[End thinking]"
LLAMA_RANDOM_SEED = -1
LLAMA_SEED_MODULUS = 2**32
MAX_LLAMA_SEED = LLAMA_SEED_MODULUS - 1
FLASH_ATTENTION_OPTIONS = ("auto", "on", "off")
KV_CACHE_OPTIONS = (
    "F16 - Maximum quality",
    "Q8 - High quality",
    "IQ4 - Low VRAM (Non-linear)",
    "Q4 - Low VRAM (Standard)",
)
KV_CACHE_TYPES = {
    "F16 - Maximum quality": "f16",
    "Q8 - High quality": "q8_0",
    "Q8_0 - Recommended": "q8_0",
    "IQ4 - Low VRAM (Non-linear)": "iq4_nl",
    "Q4 - Low VRAM (Standard)": "q4_0",
    "Q4_0 - Low VRAM": "q4_0",
    "IQ4_NL - Low VRAM / higher quality": "iq4_nl",
}

def _tensor_to_temp_png(tensor) -> Path:
    import numpy as np
    from PIL import Image

    array = (tensor.detach().cpu().numpy() * 255).clip(0, 255).astype(np.uint8)
    pil_image = Image.fromarray(array)
    fd, path = tempfile.mkstemp(prefix="llm-text-processor-", suffix=".png")
    os.close(fd)
    path = Path(path)
    with ExitStack() as cleanup:
        cleanup.callback(path.unlink, missing_ok=True)
        pil_image.save(path, format="PNG")
        cleanup.pop_all()
    return path


def tensor_to_temp_pngs(images) -> list[Path]:
    paths = []
    with ExitStack() as cleanup:
        for image in _media_slot_values(images, "image"):
            # ComfyUI IMAGE is B,H,W,C. Each batch item becomes one CLI image.
            tensors = image if hasattr(image, "dim") and image.dim() == 4 else [image]
            for tensor in tensors:
                path = _tensor_to_temp_png(tensor)
                cleanup.callback(path.unlink, missing_ok=True)
                paths.append(path)
        cleanup.pop_all()
    return paths


def _media_slot_values(inputs, prefix: str):
    if inputs is None:
        return []
    if not isinstance(inputs, dict) or "waveform" in inputs:
        return [inputs]
    return [
        inputs[name]
        for index in range(1, 10)
        if (name := f"{prefix}_{index}") in inputs and inputs[name] is not None
    ]


def audio_to_temp_wavs(audio) -> list[Path]:
    import numpy as np

    paths = []
    with ExitStack() as cleanup:
        for audio_item in _media_slot_values(audio, "audio"):
            waveform = audio_item["waveform"]
            waveforms = list(waveform) if waveform.dim() == 3 else [waveform]
            sample_rate = int(audio_item["sample_rate"])
            for item in waveforms:
                samples = item.detach().cpu().float().numpy()
                if samples.ndim == 1:
                    samples = samples[None, :]
                pcm = (samples.T.clip(-1.0, 1.0) * 32767).astype("<i2")
                fd, path = tempfile.mkstemp(prefix="llm-turbo-audio-", suffix=".wav")
                os.close(fd)
                wav_path = Path(path)
                cleanup.callback(wav_path.unlink, missing_ok=True)
                with wave.open(str(wav_path), "wb") as output:
                    output.setnchannels(samples.shape[0])
                    output.setsampwidth(2)
                    output.setframerate(sample_rate)
                    output.writeframes(pcm.tobytes())
                paths.append(wav_path)
        cleanup.pop_all()
    return paths


def _write_temp_text_file(prefix: str, text: str) -> Path:
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".txt")
    os.close(fd)
    text_path = Path(path)
    with ExitStack() as cleanup:
        cleanup.callback(text_path.unlink, missing_ok=True)
        text_path.write_text(text, encoding="utf-8", newline="\n")
        cleanup.pop_all()
    return text_path


def _write_prompt_file(prompt: str) -> Path:
    return _write_temp_text_file("llm-text-processor-prompt-", prompt.strip() + PROMPT_PADDING)


def normalize_llama_seed(seed: int) -> int:
    seed = int(seed)
    if seed == LLAMA_RANDOM_SEED:
        return LLAMA_RANDOM_SEED
    if 0 <= seed <= MAX_LLAMA_SEED:
        return seed
    return seed % LLAMA_SEED_MODULUS


def build_command(
    model_path: Path,
    mmproj_path: Path | None,
    system_prompt: str,
    images,
    audio,
    user_prompt: str,
    max_tokens: int,
    temperature: float,
    top_p: float,
    min_p: float,
    top_k: int,
    repeat_penalty: float,
    presence_penalty: float,
    context_window_size: int,
    seed: int,
    reasoning: str,
    mtp_model_path: Path | None = None,
    flash_attention: str = "auto",
    kv_cache: str = KV_CACHE_OPTIONS[0],
    executable: Path | None = None,
) -> tuple[list[str], tuple[Path | None, ...]]:
    if flash_attention not in FLASH_ATTENTION_OPTIONS:
        raise ValueError(f"Unsupported Flash Attention mode: {flash_attention}")
    if kv_cache not in KV_CACHE_TYPES:
        raise ValueError(f"Unsupported KV cache choice: {kv_cache}")

    kv_cache_type = KV_CACHE_TYPES[kv_cache]
    seed = normalize_llama_seed(seed)
    cleanup_paths = []
    cli = executable if executable is not None else ensure_llama_cli_paths().cli
    if (_media_slot_values(images, "image") or _media_slot_values(audio, "audio")) and mmproj_path is None:
        raise ValueError("Image and audio input require a selected multimodal mmproj GGUF file.")
    with ExitStack() as cleanup:
        image_paths = tensor_to_temp_pngs(images)
        cleanup_paths.extend(image_paths)
        for path in image_paths:
            cleanup.callback(path.unlink, missing_ok=True)
        audio_paths = audio_to_temp_wavs(audio)
        cleanup_paths.extend(audio_paths)
        for path in audio_paths:
            cleanup.callback(path.unlink, missing_ok=True)
        prompt_path = _write_prompt_file(user_prompt)
        cleanup_paths.append(prompt_path)
        cleanup.callback(prompt_path.unlink, missing_ok=True)
        system_prompt_path = None
        if system_prompt.strip():
            system_prompt_path = _write_temp_text_file("llm-turbo-system-", system_prompt)
            cleanup_paths.append(system_prompt_path)
            cleanup.callback(system_prompt_path.unlink, missing_ok=True)
        cleanup.pop_all()

    command = [
        str(cli),
        "-m", str(model_path),
        "-n", str(max_tokens),
        "--temp", str(temperature),
        "--top-p", str(top_p),
        "--min-p", str(min_p),
        "--top-k", str(top_k),
        "--repeat-penalty", str(repeat_penalty),
        "--presence-penalty", str(presence_penalty),
        "-c", str(context_window_size),
        "--seed", str(seed),
        "--single-turn",
        "--reasoning", reasoning,
        "--verbosity", "3",
    ]

    if system_prompt_path is not None:
        command.extend(["-sysf", str(system_prompt_path)])

    command.extend(["-f", str(prompt_path)])

    if image_paths or audio_paths:
        command.extend(["--mmproj", str(mmproj_path)])
    if image_paths:
        command.extend(["--image", ",".join(str(path) for path in image_paths)])
    if audio_paths:
        command.extend(["--audio", ",".join(str(path) for path in audio_paths)])
    command.extend(["--flash-attn", flash_attention])
    command.extend(["--cache-type-k", kv_cache_type, "--cache-type-v", kv_cache_type])
    if mtp_model_path is not None:
        command.extend([
            "--model-draft", str(mtp_model_path),
            "--spec-type", "draft-mtp",
            "--spec-draft-type-k", kv_cache_type,
            "--spec-draft-type-v", kv_cache_type,
        ])

    # LLM Turbo starts a fresh llama-cli process for every run, so prompt
    # context checkpoints cannot be reused across runs. Disable them; this
    # also avoids excess checkpoint memory use reported with Gemma 4.
    command.extend(["--ctx-checkpoints", "0"])
    return command, tuple(cleanup_paths)


def run_llama_cli(
    command: list[str],
    timeout_seconds: int,
    cleanup_paths: tuple[Path | None, ...] = (),
) -> tuple[str, str, str]:
    process = None
    prompt_text = None
    try:
        if "-f" in command:
            prompt_text = Path(command[command.index("-f") + 1]).read_text(encoding="utf-8")
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
            cwd=Path(command[0]).parent,
            env=binary_environment(Path(command[0])),
        )
        stdout, stderr = _communicate_with_interrupt(process, timeout_seconds)
        result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    except BaseException:
        clear_binary_cache()
        if process is not None:
            _stop_process(process)
        raise
    finally:
        if process is not None:
            _stop_process(process)
        # Temp prompt/image files can be large in workflows that run many times,
        # so cleanup happens even when llama.cpp exits with an error.
        for path in cleanup_paths:
            if path and path.exists():
                path.unlink()

    if result.returncode != 0:
        clear_binary_cache()
        stderr = result.stderr.strip()
        message = _parse_llama_error(stderr)
        if message:
            raise RuntimeError(message)
        raise RuntimeError(
            f"llama.cpp inference failed with exit code {result.returncode}:\n{stderr}"
        )
    response, reasoning, perf = _parse_response(result.stdout, prompt_text)
    if not perf:
        match = PERF_RE.search(result.stderr)
        perf = match.group(0) if match else ""
    count = re.search(r"(?<!prompt )eval time\s*=\s*[\d.]+\s*ms\s*/\s*(\d+)\s+tokens", result.stderr)
    speeds = re.search(r"Prompt:\s*([\d.]+)\s*t/s\s*\|\s*Generation:\s*([\d.]+)\s*t/s", perf)
    lines = [f"Prompt speed: {float(speeds.group(1)):.2f} tokens/s", f"Generation speed: {float(speeds.group(2)):.2f} tokens/s"] if speeds else []
    acceptance = re.search(r"draft acceptance\s*=\s*[\d.]+\s*\(\s*(\d+)\s+accepted\s*/\s*(\d+)\s+generated", result.stderr)
    if "--model-draft" in command and acceptance and int(acceptance.group(2)) > 0:
        lines.append(f"MTP acceptance: {100 * int(acceptance.group(1)) / int(acceptance.group(2)):.0f}%")
    if lines:
        lines.append("")
    context = re.search(r"total time\s*=\s*[\d.]+\s*ms\s*/\s*(\d+)\s+tokens", result.stderr)
    lines.append(f"Context usage: {context.group(1)} tokens" if context else "Context usage: unavailable")
    lines.append(f"Generated tokens: {count.group(1)}" if count else "Generated tokens: unavailable")
    stats = "\n".join(lines)
    return response, reasoning, stats


def _stop_process(process: subprocess.Popen) -> None:
    if os.name != "nt":
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait(timeout=3)
        return
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=3)


def _communicate_with_interrupt(process: subprocess.Popen, timeout_seconds: int) -> tuple[str, str]:
    deadline = time.monotonic() + timeout_seconds
    while True:
        if comfy.model_management.processing_interrupted():
            _stop_process(process)
            # Reset the global interrupt flag and raise the exact exception
            # ComfyUI expects so the UI reports this as an interruption.
            comfy.model_management.throw_exception_if_processing_interrupted()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _stop_process(process)
            raise TimeoutError(f"llama.cpp timed out after {timeout_seconds}s")
        try:
            return process.communicate(timeout=min(0.1, remaining))
        except subprocess.TimeoutExpired:
            continue


def _parse_response(text: str, prompt_text: str | None = None) -> tuple[str, str, str]:
    text = str(text or "")
    text = re.sub(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    text = re.sub(r"[^\n]\x08", "", text)
    text = re.sub(r"(?m)^[ \t]*[\u2800-\u28ff]+[ \t]*\r?$\n?", "", text)
    # Match llama-cli's actual user-turn echo, not a phrase in the answer.
    if prompt_text is not None:
        encoded = prompt_text.encode("utf-8")
        preview = encoded[:500].decode("utf-8", errors="replace")
        suffix = " " + PROMPT_ECHO_END if len(encoded) > 500 else ""
        echo = re.search(r"(?:^|\n)> " + re.escape(preview + suffix) + r"\r?\n", text)
        if echo:
            text = text[echo.end():]

    perf_match = PERF_RE.search(text)
    perf = perf_match.group(0).strip() if perf_match else ""
    content = text[:perf_match.start()] if perf_match else text
    content = content.strip()
    if not content.startswith(START_THINKING):
        return content, "", perf

    thinking_text = content[len(START_THINKING):]
    if END_THINKING not in thinking_text:
        return "", thinking_text.strip(), perf

    thinking, response = thinking_text.split(END_THINKING, 1)
    return response.strip(), thinking.strip(), perf


def _parse_llama_error(stderr: str) -> str:
    stderr = str(stderr or "")
    if "audio input is not supported" in stderr.casefold():
        return "Audio input is not supported by this model, or you may need to load the mmproj file."

    match = MMPROJ_EMBEDDING_MISMATCH_RE.search(stderr)
    if not match:
        return ""
    return (
        "Selected mmproj does not match the text model "
        f"(model n_embd={match.group('model')}, mmproj n_embd={match.group('mmproj')}). "
        "Choose the mmproj file that belongs to the selected GGUF model."
    )
