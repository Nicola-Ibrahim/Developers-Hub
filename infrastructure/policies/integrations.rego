package devops.integrations

default allow := false
default target_not_found := false

read_actions := {
	"integrations.provider.list",
}

admin_actions := {
	"integrations.provider.connect",
	"integrations.provider.disconnect",
	"integrations.repositories.available.list",
	"integrations.repositories.connect",
	"integrations.repositories.disconnect",
	"integrations.repository_access.list",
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
	input.action == "integrations.repositories.list"
	input.subject.role in {"developer", "admin"}
	"connections:read" in input.subject.scopes
	project_matches
}

allow if {
	input.action == "integrations.repositories.get"
	input.subject.role == "admin"
	"connections:read" in input.subject.scopes
	project_matches
	input.resource.exists == true
}

allow if {
	input.action == "integrations.repositories.get"
	input.subject.role == "developer"
	input.resource.repository_role in {"editor", "viewer"}
	"connections:read" in input.subject.scopes
	project_matches
	input.resource.exists == true
}

allow if {
	input.action == "integrations.repository_access.list"
	input.subject.role == "admin"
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

target_not_found if {
	input.action == "integrations.repositories.get"
	input.subject.role in {"developer", "admin"}
	"connections:read" in input.subject.scopes
	project_matches
	input.resource.exists == false
}
