package devops.integrations

default allow := false

read_actions := {
	"integrations.provider.list",
	"integrations.repositories.get",
	"integrations.repositories.list",
	"integrations.repository_access.list",
}

admin_actions := {
	"integrations.provider.connect",
	"integrations.provider.disconnect",
	"integrations.repositories.available.list",
	"integrations.repositories.connect",
	"integrations.repositories.disconnect",
	"integrations.repository_access.grant",
	"integrations.repository_access.revoke",
}

allow if {
	input.action in read_actions
	input.subject.role in {"developer", "admin"}
	"connections:read" in input.subject.scopes
	project_matches
}

allow if {
	input.action in admin_actions
	input.subject.role == "admin"
	"resources:write" in input.subject.scopes
	project_matches
}

project_matches if {
	is_string(input.resource.project_id)
	input.resource.project_id != ""
	input.subject.project_id == input.resource.project_id
}
