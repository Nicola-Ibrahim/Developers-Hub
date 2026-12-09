package devops.delivery

test_project_developer_can_read_provider_run if {
	allow with input as {"subject": {"id": "u1", "role": "developer", "project_id": "p1", "scopes": ["connections:read"]}, "action": "delivery.workflow_runs.get", "resource": {"kind": "delivery", "project_id": "p1", "exists": true, "repository_role": "viewer"}}
}

test_delivery_action_rejects_cross_project if {
	result := allow with input as {"subject": {"id": "u1", "role": "admin", "project_id": "p1", "scopes": ["resources:write"]}, "action": "delivery.workflow_runs.cancel", "resource": {"kind": "delivery", "project_id": "p2", "exists": true}}
	result == false
}

test_project_developer_can_trigger_provider_workflow if {
	allow with input as {"subject": {"id": "u1", "role": "developer", "project_id": "p1", "scopes": ["resources:write"]}, "action": "delivery.workflows.trigger", "resource": {"kind": "delivery", "project_id": "p1", "exists": true, "repository_role": "editor"}}
}

test_developer_viewer_cannot_trigger_workflow if {
	result := allow with input as {"subject": {"id": "u1", "role": "developer", "project_id": "p1", "scopes": ["resources:write"]}, "action": "delivery.workflows.trigger", "resource": {"kind": "delivery", "project_id": "p1", "exists": true, "repository_role": "viewer"}}
	result == false
}

test_project_admin_does_not_need_explicit_repository_role if {
	allow with input as {"subject": {"id": "u1", "role": "admin", "project_id": "p1", "scopes": ["resources:write"]}, "action": "delivery.workflows.trigger", "resource": {"kind": "delivery", "project_id": "p1", "exists": true}}
}
