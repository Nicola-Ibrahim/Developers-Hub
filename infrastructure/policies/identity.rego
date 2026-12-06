package devops.identity

default allow := false

allow if {
	is_string(input.subject.id)
	input.subject.id != ""
	input.subject.id == input.resource.owner_id
	input.action in {
		"identity.sessions.list",
		"identity.profile.get",
		"identity.security_history.list",
		"identity.csrf.rotate",
		"identity.sessions.logout",
		"identity.sessions.revoke_all",
		"identity.sessions.revoke",
		"identity.password.change",
		"identity.profile.update",
		"identity.tokens.list",
		"identity.tokens.create",
		"identity.tokens.rotate",
		"identity.tokens.revoke",
	}
	input.resource.kind in {"session", "profile", "token"}
}

allow if {
	is_string(input.subject.id)
	input.subject.id != ""
	input.action == "identity.projects.select_active"
	input.resource.kind == "session"
	input.subject.id == input.resource.owner_id
	input.subject.role in {"developer", "admin"}
	input.subject.project_id == input.resource.project_id
	is_string(input.resource.project_id)
	input.resource.project_id != ""
}
