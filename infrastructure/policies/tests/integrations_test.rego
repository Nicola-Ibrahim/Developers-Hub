package devops.integrations

test_admin_can_connect_provider_in_own_project if {
	allow with input as {"subject": {"id": "u1", "role": "admin", "project_id": "p1", "scopes": ["resources:write"]}, "action": "integrations.provider.connect", "resource": {"kind": "integrations", "project_id": "p1"}}
}

test_developer_cannot_connect_provider if {
	result := allow with input as {"subject": {"id": "u1", "role": "developer", "project_id": "p1", "scopes": ["resources:write"]}, "action": "integrations.provider.connect", "resource": {"kind": "integrations", "project_id": "p1"}}
	result == false
}

test_connector_from_other_project_denied if {
	result := allow with input as {"subject": {"id": "u1", "role": "admin", "project_id": "p1", "scopes": ["resources:write"]}, "action": "integrations.repositories.disconnect", "resource": {"kind": "integrations", "project_id": "p2"}}
	result == false
}
