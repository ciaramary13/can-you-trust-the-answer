from runlog import final_records


def rec(q, err=None, n=0):
    return {"run_id": "r", "question_id": q, "system": "s", "api_error": err, "n": n}


def test_retry_after_api_error_keeps_the_successful_call():
    out = final_records([rec("a", "402", 1), rec("b", None, 2), rec("a", None, 3)])
    assert [(r["question_id"], r["n"]) for r in out] == [("a", 3), ("b", 2)]


def test_all_attempts_failed_keeps_the_last_failure_and_success_is_not_replaced():
    assert final_records([rec("a", "e1", 1), rec("a", "e2", 2)])[0]["n"] == 2
    assert final_records([rec("a", None, 1), rec("a", "e", 2)])[0]["n"] == 1
