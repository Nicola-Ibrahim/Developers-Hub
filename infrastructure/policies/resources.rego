package devops.resources

default allow := false
default ownership_denied := false
default target_not_found := false

read_actions := {
	"resources.list",
	"resources.get",
	"resources.operations.get",
	"resources.activity.list",
}

target_read_actions := {
	"resources.get",
	"resources.operations.get",
}

allow if {
	input.action in read_actions
	role_allowed
	"resources:read" in input.subject.scopes
	project_matches
	not input.action in target_read_actions
}

allow if {
	input.action in target_read_actions
	role_allowed
	"resources:read" in input.subject.scopes
	project_matches
	input.resource.exists == true
}

allow if {
	input.action == "resources.catalog.list"
	role_allowed
	"catalog:read" in input.subject.scopes
	project_matches
}

allow if {
	input.action == "resources.database.connection.get"
	role_allowed
	"connections:read" in input.subject.scopes
	project_matches
	input.resource.exists == true
	owner_allowed
}

creation_actions := {
	"resources.database.request",
}

allow if {
	input.action in creation_actions
	role_allowed
	"resources:write" in input.subject.scopes
	project_matches
}

owned_write_actions := {
	"resources.lease.renew",
	"resources.database.delete",
}

allow if {
	input.action in owned_write_actions
	role_allowed
	"resources:write" in input.subject.scopes
	project_matches
	input.resource.exists == true
	owner_allowed
}

role_allowed if { input.subject.role in {"developer", "admin"} }
project_matches if {
	is_string(input.resource.project_id)
	input.resource.project_id != ""
	input.subject.project_id == input.resource.project_id
}
owner_allowed if { input.resource.owner_id == input.subject.id }
owner_allowed if { input.subject.role == "admin" }

targeted_actions := target_read_actions | {
	"resources.database.connection.get",
	"resources.lease.renew",
	"resources.database.delete",
}

target_not_found if {
	input.action in targeted_actions
	role_allowed
	input.subject.project_id == input.resource.project_id
	input.resource.exists == false
	"resources:read" in input.subject.scopes
}

target_not_found if {
	input.action in {
		"resources.database.connection.get",
		"resources.lease.renew",
		"resources.database.delete",
	}
	role_allowed
	input.subject.project_id == input.resource.project_id
	input.resource.exists == false
	input.action == "resources.database.connection.get"
	"connections:read" in input.subject.scopes
}

target_not_found if {
	input.action in {
		"resources.lease.renew",
		"resources.database.delete",
	}
	role_allowed
	input.subject.project_id == input.resource.project_id
	input.resource.exists == false
	"resources:write" in input.subject.scopes
}

ownership_denied if {
	input.action in {
		"resources.database.connection.get",
		"resources.lease.renew",
		"resources.database.delete",
	}
	role_allowed
	project_matches
	input.resource.exists == true
	input.resource.owner_id != input.subject.id
	input.subject.role != "admin"
	input.action == "resources.database.connection.get"
	"connections:read" in input.subject.scopes
}

ownership_denied if {
	input.action in owned_write_actions
	role_allowed
	project_matches
	input.resource.exists == true
	input.resource.owner_id != input.subject.id
	input.subject.role != "admin"
	"resources:write" in input.subject.scopes
}
