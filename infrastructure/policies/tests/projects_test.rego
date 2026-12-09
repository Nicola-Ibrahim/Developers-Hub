package devops.projects

test_default_deny if { allow == false }

test_internal_project_creation_requires_system_subject if {
	allow with input as {"subject": {"id": "00000000-0000-0000-0000-000000000000", "type": "system"}, "action": "projects.create", "resource": {"kind": "projects", "project_id": null}}
}

test_project_creation_denies_regular_subject if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "admin"}, "action": "projects.create", "resource": {"kind": "projects", "project_id": null}}
	result == false
}

test_scoped_project_read if {
	allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "projects.get", "requested_project_id": "p1", "resource": {"kind": "projects", "project_id": "p1"}}
}

test_other_project_denied if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "projects.get", "requested_project_id": "p1", "resource": {"kind": "projects", "project_id": "p2"}}
	result == false
}

test_empty_project_list_has_authenticated_decision if {
	allow with input as {"subject": {"id": "u1", "type": "user"}, "action": "projects.list", "resource": {"kind": "projects", "project_id": null}}
}

test_member_list_requires_project_role if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "projects.members.list", "requested_project_id": "p1", "resource": {"kind": "projects", "project_id": "p1"}}
	result == false
}

test_member_manage_requires_admin if {
	result := allow with input as {"subject": {"id": "u1", "type": "user", "project_role": "developer"}, "action": "projects.members.manage", "requested_project_id": "p1", "resource": {"kind": "projects", "project_id": "p1"}}
	result == false
}
