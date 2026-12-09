package devops.resources

default allow := false
default ownership_denied := false
default target_not_found := false

read_actions := {"resources.list", "resources.get", "resources.operations.get"}
target_read_actions := {"resources.get", "resources.operations.get"}
owned_write_actions := {"resources.lease.renew", "resources.database.delete"}

allow if {
	input.action in read_actions
	project_member
	project_matches
	(input.action not in target_read_actions or input.resource.exists == true)
}

allow if {
	input.action in {"resources.catalog.list", "resources.database.request"}
	project_member
	project_matches
}

allow if {
	input.action == "resources.database.connection.get"
	project_member
	project_matches
	input.resource.exists == true
	owner_allowed
}

allow if {
	input.action in owned_write_actions
	project_member
	project_matches
	input.resource.exists == true
	owner_allowed
}

project_member if { input.subject.project_role in {"developer", "admin"} }
project_matches if {
	is_string(input.resource.project_id)
	input.requested_project_id == null or input.requested_project_id == input.resource.project_id
}
owner_allowed if { input.resource.owner_id == input.subject.id }
owner_allowed if { input.subject.project_role == "admin" }

targeted_actions := target_read_actions | {
	"resources.database.connection.get",
	"resources.lease.renew",
	"resources.database.delete",
}

target_not_found if {
	input.action in targeted_actions
	project_member
	project_matches
	input.resource.exists == false
}

ownership_denied if {
	input.action in {"resources.database.connection.get"} | owned_write_actions
	project_member
	project_matches
	input.resource.exists == true
	input.resource.owner_id != input.subject.id
	input.subject.project_role != "admin"
}
