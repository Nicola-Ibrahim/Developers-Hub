package devops.integrations

default allow := false
default target_not_found := false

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
	input.action in {"integrations.provider.list", "integrations.repositories.list"}
	input.subject.project_role in {"developer", "admin"}
	project_matches
}

allow if {
	input.action == "integrations.repositories.get"
	input.subject.project_role == "admin"
	project_matches
	input.resource.exists == true
}

allow if {
	input.action == "integrations.repositories.get"
	input.subject.project_role == "developer"
	input.resource.repository_role in {"editor", "viewer"}
	project_matches
	input.resource.exists == true
}

allow if {
	input.action in admin_actions
	input.subject.project_role == "admin"
	project_matches
}

project_matches if {
	is_string(input.resource.project_id)
	input.requested_project_id == null or input.requested_project_id == input.resource.project_id
}

target_not_found if {
	input.action == "integrations.repositories.get"
	input.subject.project_role in {"developer", "admin"}
	project_matches
	input.resource.exists == false
}
