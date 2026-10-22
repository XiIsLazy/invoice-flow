from pathlib import Path

import pytest

from invoice_cleaner.settings import ConfigurationError, Settings, public_settings


def test_settings_requires_secrets() -> None:
    with pytest.raises(ConfigurationError, match="JDY_API_KEY"):
        Settings.from_env({})


def test_public_settings_redacts_secrets(tmp_path: Path) -> None:
    settings = Settings.from_env(
        {
            "JDY_API_KEY": "api-secret",
            "JDY_WEBHOOK_SECRET": "hook-secret",
            "INVOICE_CLEANER_INTERNAL_TOKEN": "internal-secret",
            "INVOICE_CLEANER_SELF_URL": "https://example.fcapp.run",
            "CONFIG_DIR": str(tmp_path),
        }
    )
    rendered = repr(public_settings(settings))
    assert "api-secret" not in rendered
    assert "hook-secret" not in rendered
    assert "internal-secret" not in rendered


def test_load_name_set_rejects_duplicates(tmp_path: Path) -> None:
    (tmp_path / "names.json").write_text('["A", "A"]', encoding="utf-8")
    settings = Settings("a", "b", "c", "https://x", None, None, tmp_path)
    with pytest.raises(ConfigurationError, match="重复"):
        settings.load_name_set("names.json")


def test_load_name_set_rejects_surrounding_spaces(tmp_path: Path) -> None:
    (tmp_path / "names.json").write_text('[" A "]', encoding="utf-8")
    settings = Settings("a", "b", "c", "https://x", None, None, tmp_path)
    with pytest.raises(ConfigurationError, match="首尾空格"):
        settings.load_name_set("names.json")


@pytest.mark.parametrize("content", ['{"name":"运费"}', '[1]', '[""]', 'not-json'])
def test_filter_file_rejects_invalid_configuration(tmp_path: Path, content: str):
    (tmp_path / "excluded_product_names.json").write_text(content, encoding="utf-8")
    settings = Settings("a", "b", "c", "https://x", None, None, tmp_path)
    with pytest.raises(ConfigurationError):
        settings.load_name_set("excluded_product_names.json")


def test_filter_file_missing_is_an_explicit_error(tmp_path: Path):
    settings = Settings("a", "b", "c", "https://x", None, None, tmp_path)
    with pytest.raises(ConfigurationError, match="excluded_product_names.json"):
        settings.load_name_set("excluded_product_names.json")


def test_empty_filter_file_can_disable_all_product_exclusions(tmp_path: Path):
    (tmp_path / "excluded_product_names.json").write_text("[]", encoding="utf-8")
    settings = Settings("a", "b", "c", "https://x", None, None, tmp_path)
    assert settings.load_name_set("excluded_product_names.json") == frozenset()


def test_deployment_config_contains_both_filter_lists():
    config = Path(__file__).resolve().parents[1] / "config"
    settings = Settings("a", "b", "c", "https://x", None, None, config)
    assert "运费" in settings.load_name_set("excluded_product_names.json")
    assert "重庆润申新材料科技有限公司" in settings.load_name_set("excluded_seller_names.json")
    keywords = settings.load_name_set("excluded_product_keywords.json")
    assert len(keywords) == 27
    assert {"咨询", "代理", "报关", "费"} <= keywords
    assert not {"服务", "保险", "食品", "电脑"} & keywords
    assert "服务组件" not in settings.load_name_set("excluded_product_names.json")
