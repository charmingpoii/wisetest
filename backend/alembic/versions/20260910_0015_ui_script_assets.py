"""Add imported Playwright assets, environments and build records."""
from alembic import op
import sqlalchemy as sa

revision = "20260910_0015"
down_revision = "20260824_0014"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ui_test_script_assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("approved_version_id", sa.Integer()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("archived_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("archived_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_table(
        "ui_test_script_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("ui_test_script_assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("entrypoint", sa.String(1000), nullable=False),
        sa.Column("config_path", sa.String(1000)),
        sa.Column("bundle_path", sa.String(1000), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("dependency_lock_hash", sa.String(64)),
        sa.Column("dependency_snapshot", sa.JSON(), nullable=False),
        sa.Column("validation_results", sa.JSON(), nullable=False),
        sa.Column("file_manifest", sa.JSON(), nullable=False),
        sa.Column("install_scripts_approved", sa.Boolean(), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
        sa.UniqueConstraint("asset_id", "version_number", name="uq_ui_test_script_version"),
    )
    op.create_table(
        "ui_test_script_builds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("script_version_id", sa.Integer(), sa.ForeignKey("ui_test_script_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("cache_key", sa.String(64)),
        sa.Column("cache_hit", sa.Boolean(), nullable=False),
        sa.Column("snapshot_path", sa.String(1000)),
        sa.Column("log_artifact_path", sa.String(1000)),
        sa.Column("runtime_metadata", sa.JSON(), nullable=False),
        sa.Column("error_category", sa.String(80)),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_table(
        "ui_test_environment_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("variables", sa.JSON(), nullable=False),
        sa.Column("secret_variables_encrypted", sa.Text()),
        sa.Column("secret_names", sa.JSON(), nullable=False),
        sa.Column("allowed_hosts", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("archived_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    for table, fields in {
        "ui_test_script_assets": ["id", "created_by"],
        "ui_test_script_versions": ["id", "asset_id", "status", "source_hash"],
        "ui_test_script_builds": ["id", "script_version_id", "status", "cache_key"],
        "ui_test_environment_profiles": ["id", "created_by"],
    }.items():
        for field in fields:
            op.create_index(f"ix_{table}_{field}", table, [field])
    for table in ["ui_test_execution_tasks", "ui_test_schedules"]:
        with op.batch_alter_table(table) as batch:
            batch.alter_column("scenario_id", existing_type=sa.Integer(), nullable=True)
            for field, target in [("script_version_id", "ui_test_script_versions"), ("environment_profile_id", "ui_test_environment_profiles")]:
                batch.add_column(sa.Column(field, sa.Integer(), nullable=True))
                batch.create_foreign_key(f"fk_{table}_{field}", target, [field], ["id"], ondelete="RESTRICT")
                batch.create_index(f"ix_{table}_{field}", [field])
            if table == "ui_test_schedules":
                batch.add_column(sa.Column("environment_profile_revision", sa.Integer(), nullable=True))
    with op.batch_alter_table("ui_test_schedules") as batch:
        batch.add_column(sa.Column("runner_config", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    with op.batch_alter_table("ui_test_case_runs") as batch:
        batch.alter_column("case_version_id", existing_type=sa.Integer(), nullable=True)


def downgrade():
    bind = op.get_bind()
    script_task_exists = bind.execute(
        sa.text("SELECT 1 FROM ui_test_execution_tasks WHERE script_version_id IS NOT NULL OR scenario_id IS NULL LIMIT 1")
    ).first()
    script_schedule_exists = bind.execute(
        sa.text("SELECT 1 FROM ui_test_schedules WHERE script_version_id IS NOT NULL OR scenario_id IS NULL LIMIT 1")
    ).first()
    script_case_run_exists = bind.execute(
        sa.text("SELECT 1 FROM ui_test_case_runs WHERE case_version_id IS NULL LIMIT 1")
    ).first()
    if script_task_exists or script_schedule_exists or script_case_run_exists:
        raise RuntimeError("Cannot downgrade while imported script execution records exist")
    for table in ["ui_test_schedules", "ui_test_execution_tasks"]:
        with op.batch_alter_table(table) as batch:
            if table == "ui_test_schedules":
                batch.drop_column("runner_config")
            for field in ["environment_profile_id", "script_version_id"]:
                batch.drop_index(f"ix_{table}_{field}")
                batch.drop_constraint(f"fk_{table}_{field}", type_="foreignkey")
                batch.drop_column(field)
            if table == "ui_test_schedules":
                batch.drop_column("environment_profile_revision")
            batch.alter_column("scenario_id", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table("ui_test_case_runs") as batch:
        batch.alter_column("case_version_id", existing_type=sa.Integer(), nullable=False)
    for table in ["ui_test_script_builds", "ui_test_script_versions", "ui_test_environment_profiles", "ui_test_script_assets"]:
        op.drop_table(table)
