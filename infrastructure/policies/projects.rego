package devops.projects

default allow := false

project_read_actions := {
	"projects.get",
	"projects.list",
}

allow if {
	input.action in project_read_actions
	input.subject.role in {"developer", "admin"}
	"resources:read" in input.subject.scopes
	input.subject.project_id == input.resource.project_id
	is_string(input.resource.project_id)
	input.resource.project_id != ""
}

allow if {
	input.action == "projects.members.list"
	input.subject.role == "admin"
	"resources:read" in input.subject.scopes
	input.subject.project_id == input.resource.project_id
	is_string(input.resource.project_id)
	input.resource.project_id != ""
}

allow if {
	input.action == "projects.members.manage"
	input.subject.role == "admin"
	"resources:write" in input.subject.scopes
	input.subject.project_id == input.resource.project_id
	is_string(input.resource.project_id)
	input.resource.project_id != ""
}

allow if {
	input.action == "projects.update"
	input.subject.role == "admin"
	"resources:write" in input.subject.scopes
	input.subject.project_id == input.resource.project_id
	is_string(input.resource.project_id)
	input.resource.project_id != ""
}

allow if {
	input.action == "projects.list"
	is_string(input.subject.id)
	input.subject.id != ""
	input.resource.project_id == null
}
