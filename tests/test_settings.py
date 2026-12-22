from lend.settings import Phone, Settings, load, save


def test_round_trip_and_private(tmp_path):
    path = tmp_path / "lend" / "settings.json"
    mine = Settings(
        auto_off_minutes=None,
        vpn_confirmed=True,
        phones={"router-1": [Phone("6a:00:5e:00:53:01", "iPhone")]},
    )
    save(mine, path)
    assert load(path) == mine
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


def test_missing_file_gives_defaults(tmp_path):
    settings = load(tmp_path / "none.json")
    assert (settings.auto_off_minutes, settings.vpn_confirmed, settings.phones) == (120, False, {})


def test_damaged_settings_are_kept_aside(tmp_path):
    path = tmp_path / "settings.json"
    for text in ("{", "[]", '{"phones": 3}', '{"auto_off_minutes": "x"}'):
        path.write_text(text)
        assert load(path) == Settings()
        assert (tmp_path / "settings.json.damaged").read_text() == text
