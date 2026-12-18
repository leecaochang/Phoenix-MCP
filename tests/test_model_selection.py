"""Model selection: automatic mode, successor mapping and the retired-versus-custom rule."""

from custom_components.phoenix_mcp.model_selection import (
    best_model, effective_model, family_key, model_runs_at_home, rank_models, successor,
)


def test_family_key_strips_versions_and_dates_but_keeps_sizes():
    assert family_key("claude-opus-4-8") == family_key("claude-opus-5-5-20260101") == "claude opus"
    assert family_key("gemini-2.5-flash") == family_key("gemini-3.8-flash") == "gemini flash"
    assert family_key("deepseek-v4-flash") == family_key("deepseek-flash") == "deepseek flash"
    assert family_key("llama-3.3-70b-instruct") != family_key("llama-3.3-8b-instruct")


def test_claude_prefers_opus_then_newest():
    models = ["claude-haiku-4-5", "claude-sonnet-5-5", "claude-opus-4-8", "claude-opus-5-5"]
    assert best_model("claude", models) == "claude-opus-5-5"
    created = {"claude-opus-4-8": 200.0, "claude-opus-5-5": 100.0}
    # A provider timestamp outranks the number parsed from the id.
    assert best_model("claude", models, created) == "claude-opus-4-8"


def test_stable_beats_preview_and_plain_beats_speed_variant():
    assert best_model("x", ["m-3-preview", "m-2"]) == "m-2"
    assert best_model("minimax", ["MiniMax-M2.7-highspeed", "MiniMax-M2.7"]) == "MiniMax-M2.7"
    assert best_model("mistral", ["mistral-small-2503", "mistral-small-latest"]) == "mistral-small-latest"


def test_gemini_prefers_hydrogen_then_flash():
    models = ["gemini-3.8-flash", "gemini-4-hydrogen", "gemini-4-neon", "gemini-4-carbon", "gemini-3.5-flash-lite"]
    assert best_model("gemini", models) == "gemini-4-hydrogen"
    # Without Hydrogen (a key whose tier does not offer it), Flash leads as before.
    assert best_model("gemini", [m for m in models if "hydrogen" not in m]) == "gemini-3.8-flash"


def test_gemini_prefers_flash_over_flash_lite_and_newest():
    models = ["gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.8-pro"]
    assert best_model("gemini", models) == "gemini-3.8-flash"


def test_empty_and_duplicate_catalogues():
    assert best_model("claude", []) == ""
    assert rank_models("x", ["a-1", "a-1", "", "a-2"]) == ["a-2", "a-1"]


def test_successor_stays_in_family_then_tier_and_never_crosses_tiers():
    models = ["deepseek-flash", "deepseek-v4-pro"]
    assert successor("deepseek", "deepseek-v4-flash", models) == "deepseek-flash"
    assert successor("deepseek", "anything", []) == ""
    # No family and no named tier: the retired id stays rather than a guess.
    assert successor("deepseek", "something-unrelated", models) == ""
    # No family left: the newest of the retired model's own tier, never the best overall.
    tiers = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-0"]
    assert successor("claude", "claude-3-haiku-legacy", tiers) == "claude-haiku-5-0"
    assert successor("claude", "claude-haiku-4-5", ["claude-opus-5-5", "claude-sonnet-5-5"]) == ""
    assert successor("openrouter", "meta-llama/llama-3.1-8b-instruct",
                     ["anthropic/claude-opus-5", "meta-llama/llama-4-scout"]) == ""


def test_a_free_model_still_moves_to_another_free_one():
    models = ["vendor/model-a:free", "vendor/other-b:free", "anthropic/claude-opus-5"]
    assert successor("openrouter", "vendor/gone-c:free", models) in {"vendor/model-a:free", "vendor/other-b:free"}
    assert successor("openrouter", "vendor/gone-c:free", ["anthropic/claude-opus-5"]) == ""


def test_a_local_ollama_account_never_chooses_a_cloud_model():
    catalogue = ["llama3.1:8b", "qwen3:14b", "gpt-oss:120b-cloud", "glm-4.6:cloud"]
    created = {"llama3.1:8b": 1.0, "qwen3:14b": 2.0, "gpt-oss:120b-cloud": 3.0, "glm-4.6:cloud": 4.0}
    assert effective_model("ollama", "", catalogue, [], created) == ("qwen3:14b", "")
    # A cloud model aliased to a plain name is excluded by what the server reported.
    assert effective_model("ollama", "", ["llama3.1:8b", "mine"], [], {"mine": 9.0}, excluded=["mine"]) \
        == ("llama3.1:8b", "")
    # A retired local model with no family left stays (and shows as gone) instead of going to the cloud.
    seen = ["qwen3:14b"]
    assert effective_model("ollama", "qwen3:14b", ["llama3.1:8b", "gpt-oss:120b-cloud"], seen, created) \
        == ("qwen3:14b", "")
    assert effective_model("ollama", "qwen3:14b", ["qwen3.5:14b", "qwen3.5:14b-cloud"], seen) \
        == ("qwen3.5:14b", "qwen3:14b")
    # An explicit pick of a cloud model the server lists is the operator's choice.
    assert effective_model("ollama", "glm-4.6:cloud", catalogue, ["glm-4.6:cloud"]) == ("glm-4.6:cloud", "")
    # The cloud kind is not the local one: its models are all cloud models.
    assert effective_model("ollama_cloud", "", ["gpt-oss:120b-cloud"], []) == ("gpt-oss:120b-cloud", "")


def test_a_model_runs_at_home_only_on_a_local_server_without_the_cloud_tag():
    assert model_runs_at_home("ollama", "qwen3:14b", "http://192.168.1.20:11434")
    assert model_runs_at_home("local_openai", "llama", "http://ollama.local:8080/v1")
    assert model_runs_at_home("local_decision", "llama", None)
    # A cloud-tagged model on a local Ollama server runs on ollama.com.
    assert not model_runs_at_home("ollama", "gpt-oss:120b-cloud", "http://127.0.0.1:11434")
    assert not model_runs_at_home("local_decision", "glm-4.6:cloud", "http://127.0.0.1:11434/v1")
    # A local kind at a public address is not a server in the home.
    assert not model_runs_at_home("ollama", "qwen3:14b", "http://81.2.69.160:11434")
    assert not model_runs_at_home("local_openai", "llama", "http://[2a00:1450::1]:8080/v1")
    assert not model_runs_at_home("ollama", "qwen3:14b", "http://[bad")
    assert not model_runs_at_home("anthropic", "claude-opus-5-5", "https://api.anthropic.com")
    # A plain-named model the local server reported as running elsewhere is not at home.
    assert not model_runs_at_home("ollama", "mine", "http://127.0.0.1:11434", remote=True)


def test_an_acting_model_the_server_reported_as_remote_does_not_run_at_home():
    """A plain-named Ollama model listed as remote by its server never reads Health unmasked."""
    from unittest.mock import MagicMock

    from custom_components.phoenix_mcp.llm.accounts import AgentCliStore
    from custom_components.phoenix_mcp.request_authority import (
        acting_model, acting_model_at_home, note_acting_model,
    )

    store = AgentCliStore(MagicMock())
    store._data = {
        "away": {"kind": "ollama", "base_url": "http://127.0.0.1:11434", "model": "mine",
                 "catalog": {"models": ["mine", "qwen3:14b"], "remote": ["mine"]}},
        "home": {"kind": "ollama", "base_url": "http://127.0.0.1:11434", "model": "qwen3:14b",
                 "catalog": {"models": ["mine", "qwen3:14b"], "remote": ["mine"]}},
    }
    token = acting_model.set(None)
    try:
        away = store.resolve("away")
        assert away is not None and away.remote is True
        note_acting_model(away)
        assert acting_model_at_home() is False
        home = store.resolve("home")
        assert home is not None and home.remote is False
        note_acting_model(home)
        assert acting_model_at_home() is True
    finally:
        acting_model.reset(token)


def test_automatic_mode_follows_the_catalogue():
    assert effective_model("claude", "", ["claude-opus-4-8"], []) == ("claude-opus-4-8", "")
    assert effective_model("claude", "", ["claude-opus-4-8", "claude-opus-5-5"], []) == ("claude-opus-5-5", "")
    assert effective_model("claude", "", [], []) == ("", "")


def test_retired_model_is_replaced_but_custom_model_is_not():
    catalogue = ["deepseek-flash", "deepseek-v4-pro"]
    # Listed before, gone now: retired, so replaced by its family's successor.
    assert effective_model("deepseek", "deepseek-v4-flash", catalogue, ["deepseek-v4-flash"]) \
        == ("deepseek-flash", "deepseek-v4-flash")
    # Never listed: a custom deployment, left exactly as the operator wrote it.
    assert effective_model("deepseek", "my-finetune", catalogue, []) == ("my-finetune", "")
    # Still listed: an explicit choice is never overridden by a newer model.
    assert effective_model("deepseek", "deepseek-v4-pro", catalogue, ["deepseek-v4-pro"]) \
        == ("deepseek-v4-pro", "")
    # Provider unreachable (empty catalogue): nothing changes.
    assert effective_model("deepseek", "deepseek-v4-flash", [], ["deepseek-v4-flash"]) \
        == ("deepseek-v4-flash", "")


def test_eligible_pool_narrows_automatic_choice_only():
    catalogue = ["a-3", "a-2"]
    assert effective_model("x", "", catalogue, [], None, eligible=["a-2"]) == ("a-2", "")
    # An explicit id that is still listed stays even when not eligible.
    assert effective_model("x", "a-3", catalogue, ["a-3"], None, eligible=["a-2"]) == ("a-3", "")


def test_automatic_mode_avoids_previews_speed_tiers_and_domain_models_where_ids_say_nothing():
    """Catalogues whose rows share one creation time, or hide preview status, rank by tier words.

    Groq, NVIDIA and OpenCode give no usable creation time or preview flag, so the
    version numbers in the ids decided before: a preview, a writing fine-tune or a
    speed tier won. Meta's newest model is a preview at the highest price.
    """
    groq = ["qwen/qwen3.8-27b", "meta-models/muse-spark-open", "minimaxai/minimax-m2.7",
            "openai/gpt-oss-20b", "openai/gpt-oss-120b", "llama-3.3-70b-versatile"]
    assert best_model("groq", groq, {m: 1.0 for m in groq} | {"qwen/qwen3.8-27b": 9.0}) == "openai/gpt-oss-120b"
    nvidia = ["writer/palmyra-creative-122b", "meta/codellama-70b", "nvidia/nemotron-3-super-120b-a12b",
              "moonshotai/kimi-k2.6", "z-ai/glm-5.3"]
    assert best_model("nvidia", nvidia, {m: 735790403.0 for m in nvidia}) == "nvidia/nemotron-3-super-120b-a12b"
    opencode = ["glm-5.3-flash", "glm-5.3", "kimi-k3", "deepseek-v4-pro"]
    assert best_model("opencode", opencode, {m: 1794454934.0 for m in opencode}) == "glm-5.3"
    meta = ["muse-wonder-1.0", "muse-spark-1.3", "muse-ember-1.0"]
    assert rank_models("meta", meta, {"muse-wonder-1.0": 3.0, "muse-ember-1.0": 2.0, "muse-spark-1.3": 1.0}) == [
        "muse-spark-1.3", "muse-ember-1.0", "muse-wonder-1.0"]
    # Large 4 is what Mistral names to replace Medium.
    assert best_model("mistral", ["mistral-medium-latest", "mistral-large-latest", "mistral-small-latest"]) == "mistral-large-latest"


def test_openai_automatic_mode_takes_sol_not_the_newest_flagship():
    """Astra costs four times Sol; a specialized configuration never becomes the automatic model."""
    models = ["gpt-6.3-astra", "gpt-6.3-astra-healthcare", "gpt-6.2-sol-healthcare", "gpt-6.2-astra-law",
              "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-luna", "gpt-5.4"]
    created = {model: float(index) for index, model in enumerate(reversed(models))}
    assert best_model("chatgpt", models, created) == "gpt-6.2-sol"
    without_sol = [m for m in models if "sol" not in m]
    assert best_model("chatgpt", without_sol, created) == "gpt-6.1-terra"
    ranked = rank_models("chatgpt", models, created)
    assert ranked.index("gpt-6.3-astra") < ranked.index("gpt-6.3-astra-healthcare")


def test_minimax_keeps_its_own_model_before_one_it_resells():
    models = ["DeepSeek-Flash", "MiniMax-M4", "MiniMax-M4-Highspeed", "MiniMax-M3"]
    assert best_model("minimax", models, {"DeepSeek-Flash": 9.0, "MiniMax-M4": 5.0}) == "MiniMax-M4"


def test_a_retiring_kimi_model_moves_to_its_named_replacement():
    assert effective_model("kimi", "kimi-k2.7-code", ["kimi-k3", "kimi-k3.1-pro"],
                           ["kimi-k2.7-code", "kimi-k3", "kimi-k3.1-pro"], None, None,
                           {"kimi-k2.7-code": "kimi-k3.1-pro"}) == ("kimi-k3.1-pro", "kimi-k2.7-code")
