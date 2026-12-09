package devops.identity

test_trusted_system_operations_allowed if {
	allow with input as {
		"subject": {"id": "00000000-0000-0000-0000-000000000000", "role": "system"},
		"action": "identity.users.create",
		"resource": {"kind": "system"},
	}
}

test_unlisted_system_operation_denied if {
	not allow with input as {
		"subject": {"id": "00000000-0000-0000-0000-000000000000", "role": "system"},
		"action": "identity.profile.get",
		"resource": {"kind": "system"},
	}
}

test_fake_system_subject_denied if {
	not allow with input as {
		"subject": {"id": "user-a", "role": "system"},
		"action": "identity.users.create",
		"resource": {"kind": "system"},
	}
}

test_profile_owner_allowed if {
	allow with input as {
		"subject": {"id": "user-a"},
		"action": "identity.profile.get",
		"resource": {"kind": "profile", "owner_id": "user-a"},
	}
}

test_profile_other_owner_denied if {
	not allow with input as {
		"subject": {"id": "user-a"},
		"action": "identity.profile.get",
		"resource": {"kind": "profile", "owner_id": "user-b"},
	}
}

test_session_owner_allowed if {
	allow with input as {
		"subject": {"id": "user-a"},
		"action": "identity.sessions.list",
		"resource": {"kind": "session", "owner_id": "user-a"},
	}
}

test_session_other_owner_denied if {
	not allow with input as {
		"subject": {"id": "user-a"},
		"action": "identity.sessions.list",
		"resource": {"kind": "session", "owner_id": "user-b"},
	}
}

test_token_other_owner_denied if {
	not allow with input as {
		"subject": {"id": "user-a"},
		"action": "identity.tokens.rotate",
		"resource": {"kind": "token", "owner_id": "user-b"},
	}
}

test_missing_subject_denied if {
	not allow with input as {
		"subject": {"id": null},
		"action": "identity.sessions.list",
		"resource": {"kind": "session", "owner_id": null},
	}
}

test_select_current_membership_allowed if {
	allow with input as {
		"subject": {"id": "user-a", "project_id": "project-a", "role": "developer"},
		"action": "identity.projects.select_active",
		"resource": {"kind": "session", "owner_id": "user-a", "project_id": "project-a"},
	}
}

test_select_other_membership_denied if {
	not allow with input as {
		"subject": {"id": "user-a", "project_id": "project-a", "role": "developer"},
		"action": "identity.projects.select_active",
		"resource": {"kind": "session", "owner_id": "user-a", "project_id": "project-b"},
	}
}
