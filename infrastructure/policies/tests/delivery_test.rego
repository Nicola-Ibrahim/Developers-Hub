package devops.delivery

test_project_developer_can_read_provider_run if {
	allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "delivery.workflow_runs.get", "requested_project_id": "p1", "resource": {"kind": "delivery", "project_id": "p1", "exists": true, "repository_role": "viewer"}}
}

test_delivery_action_rejects_cross_project if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "admin"}, "action": "delivery.workflow_runs.cancel", "requested_project_id": "p1", "resource": {"kind": "delivery", "project_id": "p2", "exists": true}}
	result == false
}

test_project_developer_can_trigger_provider_workflow if {
	allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "delivery.workflows.trigger", "requested_project_id": "p1", "resource": {"kind": "delivery", "project_id": "p1", "exists": true, "repository_role": "editor"}}
}

test_developer_viewer_cannot_trigger_workflow if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "delivery.workflows.trigger", "requested_project_id": "p1", "resource": {"kind": "delivery", "project_id": "p1", "exists": true, "repository_role": "viewer"}}
	result == false
}

test_project_admin_does_not_need_explicit_repository_role if {
	allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "admin"}, "action": "delivery.workflows.trigger", "requested_project_id": "p1", "resource": {"kind": "delivery", "project_id": "p1", "exists": true}}
}

test_admin_cannot_read_run_without_existence_fact if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "admin"}, "action": "delivery.workflow_runs.get", "requested_project_id": "p1", "resource": {"kind": "delivery", "project_id": "p1"}}
	result == false
}

test_developer_cannot_list_runs_without_repository_permission if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "delivery.workflow_runs.list", "requested_project_id": "p1", "resource": {"kind": "delivery", "project_id": "p1", "exists": true}}
	result == false
}

test_developer_cannot_list_runs_without_confirmed_repository if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "delivery.workflow_runs.list", "requested_project_id": "p1", "resource": {"kind": "delivery", "project_id": "p1", "repository_role": "viewer"}}
	result == false
}
