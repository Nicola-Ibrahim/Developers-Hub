package devops.identity

default allow := false

allow if {
	input.subject.type == "system"
	input.subject.id == "00000000-0000-0000-0000-000000000000"
	input.resource.kind == "system"
	input.action in {
		"identity.users.create",
		"identity.users.status.change",
		"identity.password_setup.start",
	}
}

allow if {
	input.subject.type == "user"
	is_string(input.subject.id)
	is_string(input.resource.owner_id)
	input.subject.id == input.resource.owner_id
	input.resource.kind in {"session", "profile", "identity"}
	input.action in {
		"identity.sessions.list",
		"identity.profile.get",
		"identity.csrf.rotate",
		"identity.sessions.logout",
		"identity.sessions.revoke_all",
		"identity.sessions.revoke",
		"identity.password.change",
		"identity.profile.update",
	}
}

allow if {
	input.subject.type == "user"
	is_string(input.subject.id)
	input.action == "identity.projects.select_active"
	input.resource.kind == "session"
	input.subject.id == input.resource.owner_id
	input.subject.project_role in {"developer", "admin"}
	is_string(input.resource.project_id)
	is_string(input.requested_project_id)
	input.resource.project_id == input.requested_project_id
}
