"""Verify saved benchmark snapshots with SELECTs on the isolated database."""

from uuid import UUID
import json

from benchmarks.live import command


def evidence(compose_project, drawing_ids):
    if compose_project == "mande":
        raise ValueError("The primary Compose project is outside this analysis.")
    ids = [str(UUID(value)) for value in drawing_ids]
    if not ids:
        raise ValueError("No benchmark drawings to verify.")
    containers = command("docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={compose_project}",
                         "--filter", "label=com.docker.compose.service=postgres").decode().split()
    if len(containers) != 1:
        raise ValueError("Expected exactly one running isolated PostgreSQL container.")
    primary = command("docker", "ps", "-q", "--filter", "name=^/me_postgres$").decode().strip()
    if containers[0] == primary:
        raise ValueError("Refusing the primary PostgreSQL container.")
    drawing_ids = ",".join(f"'{uid}'::uuid" for uid in ids)
    sql = f"""
    BEGIN READ ONLY;
    SELECT json_build_object(
        'database', current_database(),
        'read_only', current_setting('transaction_read_only'),
        'version', (SELECT version_num FROM alembic_version),
        'drawings', (SELECT json_agg(json_build_object(
            'id', d.id, 'source_sha256', d.content_sha256, 'status', d.status,
            'units_confirmed', d.units_confirmed, 'warnings', d.warnings, 'project_code', p.code,
            'sheets', (SELECT coalesce(json_agg(s ORDER BY s.label), '[]'::json) FROM cad_sheets s WHERE s.drawing_id = d.id),
            'items', (SELECT coalesce(json_agg(json_build_object(
                'id', b.id, 'horizontal_qty', b.horizontal_qty::text,
                'total_qty', b.total_qty::text, 'sheet_breakdown', b.sheet_breakdown) ORDER BY b.id), '[]'::json)
             FROM boq_items b WHERE b.drawing_id = d.id AND NOT b.sheet_excluded),
            'block_rules', (SELECT coalesce(json_agg(json_build_object(
                'name', mm.block_name, 'rule', mm.cad_block_rule, 'global', mm.project_id IS NULL)
                ORDER BY mm.project_id NULLS FIRST), '[]'::json)
             FROM mapping_memories mm WHERE mm.cad_block_rule IS NOT NULL
             AND (mm.project_id IS NULL OR mm.project_id = d.project_id))
        )) FROM drawings d JOIN projects p ON p.id = d.project_id WHERE d.id IN ({drawing_ids}))
    );
    ROLLBACK;
    """
    result = json.loads(command("docker", "exec", "-i", containers[0], "psql", "-XqAt",
                                "-v", "ON_ERROR_STOP=1", "-U", "mande_e2e_app", "-d", "mande_e2e",
                                data=sql.encode()))
    if result["database"] != "mande_e2e" or result["read_only"] != "on":
        raise ValueError("Expected a read-only transaction on mande_e2e.")
    if {drawing["id"] for drawing in result["drawings"] or []} != set(ids):
        raise ValueError("The saved benchmark drawing IDs were not all present in mande_e2e.")
    if any(not item["project_code"].startswith("BENCH-") for item in result["drawings"]):
        raise ValueError("Expected Phase 5 benchmark projects.")
    return result
