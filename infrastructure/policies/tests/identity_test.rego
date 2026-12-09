package devops.identity

test_trusted_system_operations_allowed if {
	allow with input as {"subject": {"id": "00000000-0000-0000-0000-000000000000", "type": "system"}, "action": "identity.users.create", "resource": {"kind": "system"}}
}

test_unlisted_system_operation_denied if {
	not allow with input as {"subject": {"id": "00000000-0000-0000-0000-000000000000", "type": "system"}, "action": "identity.profile.get", "resource": {"kind": "system"}}
}

test_fake_system_subject_denied if {
	not allow with input as {"subject": {"id": "user-a", "type": "system"}, "action": "identity.users.create", "resource": {"kind": "system"}}
}

test_profile_owner_allowed if {
	allow with input as {"subject": {"id": "user-a", "type": "user"}, "action": "identity.profile.get", "resource": {"kind": "profile", "owner_id": "user-a"}}
}

test_profile_other_owner_denied if {
	not allow with input as {"subject": {"id": "user-a", "type": "user"}, "action": "identity.profile.get", "resource": {"kind": "profile", "owner_id": "user-b"}}
}

test_session_owner_allowed if {
	allow with input as {"subject": {"id": "user-a", "type": "user"}, "action": "identity.sessions.list", "resource": {"kind": "session", "owner_id": "user-a"}}
}

test_session_other_owner_denied if {
	not allow with input as {"subject": {"id": "user-a", "type": "user"}, "action": "identity.sessions.list", "resource": {"kind": "session", "owner_id": "user-b"}}
}

test_unknown_token_action_denied if {
	not allow with input as {"subject": {"id": "user-a", "type": "user"}, "action": "identity.tokens.rotate", "resource": {"kind": "token", "owner_id": "user-a"}}
}

test_missing_subject_denied if {
	not allow with input as {"subject": {"id": null, "type": "user"}, "action": "identity.sessions.list", "resource": {"kind": "session", "owner_id": null}}
}

test_select_current_membership_allowed if {
	allow with input as {"subject": {"id": "user-a", "type": "user", "project_role": "developer"}, "action": "identity.projects.select_active", "requested_project_id": "project-a", "resource": {"kind": "session", "owner_id": "user-a", "project_id": "project-a"}}
}

test_select_other_membership_denied if {
	not allow with input as {"subject": {"id": "user-a", "type": "user", "project_role": "developer"}, "action": "identity.projects.select_active", "requested_project_id": "project-a", "resource": {"kind": "session", "owner_id": "user-a", "project_id": "project-b"}}
}

test_select_project_without_membership_role_denied if {
	not allow with input as {"subject": {"id": "user-a", "type": "user"}, "action": "identity.projects.select_active", "requested_project_id": "project-a", "resource": {"kind": "session", "owner_id": "user-a", "project_id": "project-a"}}
}
