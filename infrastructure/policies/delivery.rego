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
	input.subject.project_role == "admin"
	project_matches
	input.resource.exists != false
}

allow if {
	input.action in read_actions
	input.subject.project_role == "developer"
	input.resource.repository_role in {"editor", "viewer"}
	project_matches
	input.resource.exists != false
}

allow if {
	input.action in write_actions
	input.subject.project_role == "admin"
	project_matches
	input.resource.exists != false
}

allow if {
	input.action in write_actions
	input.subject.project_role == "developer"
	input.resource.repository_role == "editor"
	project_matches
	input.resource.exists != false
}

project_matches if {
	is_string(input.resource.project_id)
	input.requested_project_id == null or input.requested_project_id == input.resource.project_id
}

target_not_found if {
	input.action in read_actions | write_actions
	input.subject.project_role in {"developer", "admin"}
	project_matches
	input.resource.exists == false
}
