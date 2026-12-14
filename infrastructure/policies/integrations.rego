package devops.integrations

import data.devops.common

default allow := false

default target_not_found := false

default repository_visibility := null

repository_visibility := "all" if {
	input.action == "integrations.repositories.list"
	input.subject.project_role == "admin"
}

repository_visibility := "all" if {
	input.action == "services.list"
	input.subject.project_role == "admin"
}

repository_visibility := "assigned" if {
	input.action == "integrations.repositories.list"
	input.subject.project_role == "developer"
}

repository_visibility := "assigned" if {
	input.action == "services.list"
	input.subject.project_role == "developer"
}

project_admin_actions := {"integrations.provider.connect"}

connector_admin_actions := {
	"integrations.provider.disconnect",
	"integrations.repositories.available.list",
	"integrations.repositories.connect",
	"integrations.repositories.create",
	"integrations.source_import.review",
	"integrations.source_import.publish",
}

repository_admin_actions := {
	"integrations.repositories.disconnect",
	"integrations.repository_access.list",
	"integrations.repository_access.grant",
	"integrations.repository_access.revoke",
}

targeted_actions := (connector_admin_actions | repository_admin_actions) | {"integrations.repositories.get"}

allow if {
	input.action in {"integrations.provider.list", "integrations.repositories.list"}
	common.authenticated_user
	input.subject.project_role in {"developer", "admin"}
	common.project_matches
}

allow if {
	input.action == "integrations.repositories.get"
	common.authenticated_user
	input.subject.project_role == "admin"
	common.project_matches
	input.resource.exists == true
}

allow if {
	input.action == "integrations.repositories.get"
	common.authenticated_user
	input.subject.project_role == "developer"
	input.resource.repository_role in {"editor", "viewer"}
	common.project_matches
	input.resource.exists == true
}

allow if {
	input.action in project_admin_actions
	common.authenticated_user
	input.subject.project_role == "admin"
	common.project_matches
}

allow if {
	input.action in connector_admin_actions
	common.authenticated_user
	input.subject.project_role == "admin"
	common.project_matches
	input.resource.exists == true
}

allow if {
	input.action in repository_admin_actions
	common.authenticated_user
	input.subject.project_role == "admin"
	common.project_matches
	input.resource.exists == true
}

target_not_found if {
	input.action in targeted_actions
	common.authenticated_user
	input.subject.project_role == "admin"
	common.project_matches
	input.resource.exists == false
}

target_not_found if {
	input.action == "integrations.repositories.get"
	common.authenticated_user
	input.subject.project_role == "developer"
	common.project_matches
	input.resource.exists == false
}
