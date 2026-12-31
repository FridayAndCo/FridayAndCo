"""LLM client: OpenAI-compatible chat completions, stdlib only.
(Port of Velvet Empire Hotel's client, extended for multi-turn scenes.)

Config lives in llm_config.json beside this file. The game treats the LLM as
best-effort: every call can fail, and the UI shows a clean error. The LLM
only ever provides VOICE - it never decides mechanical outcomes.
"""
import json
import urllib.request

DEFAULT_CONFIG = {
    "llm": {
        "enabled": True,
        "base_url": "http://127.0.0.1:8080/v1",
        "model": "local-model",
        "api_key": "",
        "timeout": 300,
        "temperature": 0.8,
        "max_tokens": 4096,
        "num_ctx": 8192,
    }
}

CONFIG_PATH = __file__.replace("llm.py", "llm_config.json")


class LLMError(Exception):
    pass


def strip_thinking(text):
    """Remove <think>...</think> blocks from a reply (Qwen3 / DeepSeek /
    reasoning models). An unclosed trailing <think> (budget ran out mid-
    thought) drops everything from the tag on. Returns the cleaned text."""
    import re
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"<think>.*", "", text, flags=re.S)
    # collapse horizontal whitespace per line only - newlines must
    # survive (parsers like _parse_moment split on them)
    return "\n".join(" ".join(ln.split()) for ln in text.splitlines() if ln.split())


def load_config(path=None):
    """Load the user config over the defaults. A malformed file used to be
    swallowed silently and the game ran on hardcoded defaults - a typo like
    `"temperature": .75` (invalid JSON: no leading zero) turned into a
    confusing 'LLM unreachable' against the wrong server. Now the error is
    recorded on the returned dict under cfg["_config_error"] so the UI can
    show it. A missing file is not an error (defaults are fine)."""
    path = path or CONFIG_PATH
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg["_config_error"] = ""
    try:
        with open(path) as fh:
            user = json.load(fh)
        for section, values in user.items():
            if isinstance(values, dict) and isinstance(cfg.get(section), dict):
                cfg[section].update(values)
            else:
                cfg[section] = values
    except OSError:
        pass  # no config file: defaults are fine
    except json.JSONDecodeError as ex:
        cfg["_config_error"] = ("llm_config.json is not valid JSON (%s) - "
                                "using defaults" % ex)
    return cfg


class LLMClient:
    def __init__(self, cfg=None, fetch=None):
        cfg = (cfg or load_config()).get("llm", {})
        self.enabled = bool(cfg.get("enabled", True))
        self.base_url = (cfg.get("base_url") or "http://local/v1").rstrip("/")
        self.model = cfg.get("model", "local-model")
        self.api_key = cfg.get("api_key", "")
        self.timeout = float(cfg.get("timeout", 300))
        self.temperature = float(cfg.get("temperature", 0.8))
        self.max_tokens = int(cfg.get("max_tokens", 4096))
        self.num_ctx = int(cfg.get("num_ctx", 8192) or 0)
        self._fetch = fetch

    def chat(self, messages, max_tokens=None, thinking=None):
        """Multi-turn completion. messages: [{role, content}, ...].
        Returns the assistant text (thinking blocks stripped) or raises
        LLMError. thinking=True/False sends chat_template_kwargs for
        reasoning models (llama.cpp / Qwen3); None leaves the model's
        own default."""
        if not self.enabled:
            raise LLMError("llm disabled")
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": max_tokens or self.max_tokens,
            "stream": False,
            **({"num_ctx": self.num_ctx} if self.num_ctx else {}),
            **({"chat_template_kwargs": {"thinking": thinking}} if thinking is not None else {}),
        }
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        if self.api_key:
            req.add_header("Authorization", "Bearer " + self.api_key)
        try:
            if self._fetch is not None:
                body = self._fetch(req)
            else:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    body = r.read()
            data = json.loads(body.decode("utf-8"))
            msg = data["choices"][0]["message"]
            text = msg.get("content", "")
            if isinstance(text, list):  # some servers send content parts
                text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
            text = strip_thinking(str(text))
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError("%s: %s" % (type(exc).__name__, exc))
        if not text or not text.strip():
            raise LLMError("empty response")
        return text.strip()
