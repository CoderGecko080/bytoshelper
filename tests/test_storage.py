from bytoshelper.storage import Database


def test_bootstrap_and_usage_round_trip(tmp_path):
    database = Database(tmp_path / "bytos.db")
    database.ensure_bootstrap_user("dev-token", rpm=15)
    database.ensure_bootstrap_user("dev-token", rpm=15)
    user = database.authenticate("dev-token")
    assert user.rpm == 15
    database.record_usage(
        user_id=user.id,
        request_id="req_1",
        model="standard-upstream",
        prompt_tokens=10,
        completion_tokens=4,
        estimated=True,
    )
    database.record_usage(
        user_id=user.id,
        request_id="req_2",
        model="standard-upstream",
        prompt_tokens=3,
        completion_tokens=1,
        estimated=False,
    )
    summary = database.usage_summary(user.id)
    assert summary.requests == 2
    assert summary.prompt_tokens == 13
    assert summary.completion_tokens == 5
    assert summary.by_model[0]["model"] == "standard-upstream"


def test_rejects_unknown_token(tmp_path):
    database = Database(tmp_path / "bytos.db")
    database.ensure_bootstrap_user("dev-token", rpm=15)
    try:
        database.authenticate("nope")
    except Exception as exc:
        assert "Invalid" in str(exc)
    else:
        raise AssertionError("expected authentication to fail")
