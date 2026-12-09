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

test_admin_can_read_any_connected_repository_in_project if {
	allow with input as {"subject": {"id": "u1", "role": "admin", "project_id": "p1", "scopes": ["connections:read"]}, "action": "integrations.repositories.get", "resource": {"kind": "integrations", "project_id": "p1", "exists": true}}
}

test_developer_requires_repository_role_to_read_repository if {
	allow with input as {"subject": {"id": "u1", "role": "developer", "project_id": "p1", "scopes": ["connections:read"]}, "action": "integrations.repositories.get", "resource": {"kind": "integrations", "project_id": "p1", "exists": true, "repository_role": "viewer"}}
}

test_developer_without_repository_role_is_denied if {
	result := allow with input as {"subject": {"id": "u1", "role": "developer", "project_id": "p1", "scopes": ["connections:read"]}, "action": "integrations.repositories.get", "resource": {"kind": "integrations", "project_id": "p1", "exists": true}}
	result == false
}

test_only_project_admin_can_list_repository_members if {
	result := allow with input as {"subject": {"id": "u1", "role": "developer", "project_id": "p1", "scopes": ["connections:read", "resources:write"]}, "action": "integrations.repository_access.list", "resource": {"kind": "integrations", "project_id": "p1"}}
	result == false
}
