package devops.delivery

default allow := false
default target_not_found := false

read_actions := {
	"delivery.workflows.list",
	"delivery.workflow_runs.list",
	"delivery.workflow_runs.get",
	"delivery.workflow_runs.logs.get",
	"delivery.deployments.list",
	"delivery.deployments.get",
}

write_actions := {
	"delivery.workflows.trigger",
	"delivery.workflow_runs.retry",
	"delivery.workflow_runs.cancel",
}

allow if {
	input.action in read_actions
	input.subject.role == "admin"
	"connections:read" in input.subject.scopes
	project_matches
	input.resource.exists == true
}

allow if {
	input.action in read_actions
	input.subject.role == "developer"
	input.resource.repository_role in {"editor", "viewer"}
	"connections:read" in input.subject.scopes
	project_matches
	input.resource.exists == true
}

allow if {
	input.action in write_actions
	input.subject.role == "admin"
	"resources:write" in input.subject.scopes
	project_matches
	input.resource.exists == true
}

allow if {
	input.action in write_actions
	input.subject.role == "developer"
	input.resource.repository_role == "editor"
	"resources:write" in input.subject.scopes
	project_matches
	input.resource.exists == true
}

project_matches if {
	is_string(input.resource.project_id)
	input.resource.project_id != ""
	input.subject.project_id == input.resource.project_id
}

target_not_found if {
	input.action in read_actions
	input.subject.role in {"developer", "admin"}
	"connections:read" in input.subject.scopes
	project_matches
	input.resource.exists == false
}

target_not_found if {
	input.action in write_actions
	input.subject.role in {"developer", "admin"}
	"resources:write" in input.subject.scopes
	project_matches
	input.resource.exists == false
}
