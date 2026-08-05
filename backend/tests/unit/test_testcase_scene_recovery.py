from app.db.models import TestCase, TestCaseOutline
from app.services.testcase_scene_recovery import recover_missing_outline_scenes


def _add_case(db_session, outline_id: int, scene_index: int, title: str) -> None:
    db_session.add(
        TestCase(
            outline_id=outline_id,
            scene_index=scene_index,
            title=title,
            steps=[{"step_no": 1, "action": "操作"}],
            expected_result="系统返回结果",
        )
    )


def test_scene_recovery_dry_run_does_not_write_database(db_session):
    outline = TestCaseOutline(
        title="待恢复大纲",
        supplement="登录测试",
        scenes=[],
        status="completed",
    )
    db_session.add(outline)
    db_session.flush()
    _add_case(db_session, outline.id, 0, "正确密码登录")
    _add_case(db_session, outline.id, 1, "退出登录")
    db_session.commit()

    parsed_scenes = [
        {"scene": "用户登录", "requirement": "身份认证"},
        {"scene": "用户退出", "requirement": "身份认证"},
    ]
    results = recover_missing_outline_scenes(
        db_session,
        apply=False,
        parser=lambda *args, **kwargs: (parsed_scenes, "登录测试"),
    )

    db_session.refresh(outline)
    assert outline.scenes == []
    assert len(results) == 1
    assert results[0].status == "would_recover"
    assert results[0].parsed_count == 2
    assert results[0].max_scene_index == 1


def test_scene_recovery_apply_restores_scenes_without_rematching_cases(db_session):
    outline = TestCaseOutline(
        title="待恢复大纲",
        supplement="登录测试",
        scenes=[],
        total_scenes=0,
        status="completed",
    )
    db_session.add(outline)
    db_session.flush()
    _add_case(db_session, outline.id, 0, "正确密码登录")
    _add_case(db_session, outline.id, 1, "退出登录")
    db_session.commit()

    parsed_scenes = [
        {"scene": "用户登录", "requirement": "身份认证"},
        {"scene": "用户退出", "requirement": "身份认证"},
    ]
    results = recover_missing_outline_scenes(
        db_session,
        apply=True,
        parser=lambda *args, **kwargs: (parsed_scenes, "登录测试"),
    )

    db_session.refresh(outline)
    case_indexes = [
        row[0]
        for row in (
            db_session.query(TestCase.scene_index)
            .filter(TestCase.outline_id == outline.id)
            .order_by(TestCase.id.asc())
            .all()
        )
    ]
    assert outline.scenes == parsed_scenes
    assert outline.total_scenes == 2
    assert case_indexes == [0, 1]
    assert results[0].status == "recovered"


def test_scene_recovery_rejects_parsed_scenes_that_do_not_cover_case_indexes(db_session):
    outline = TestCaseOutline(title="索引不匹配", supplement="登录测试", scenes=[])
    db_session.add(outline)
    db_session.flush()
    _add_case(db_session, outline.id, 1, "退出登录")
    db_session.commit()

    results = recover_missing_outline_scenes(
        db_session,
        apply=True,
        parser=lambda *args, **kwargs: ([{"scene": "用户登录"}], "登录测试"),
    )

    db_session.refresh(outline)
    assert outline.scenes == []
    assert results[0].status == "error"
    assert "无法覆盖最大 scene_index=1" in results[0].message
