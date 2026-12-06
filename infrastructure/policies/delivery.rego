package devops.delivery

default allow := false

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
	input.subject.role in {"developer", "admin"}
	input.resource.repository_role in {"editor", "viewer"}
	"connections:read" in input.subject.scopes
	project_matches
}

allow if {
	input.action in write_actions
	input.subject.role in {"developer", "admin"}
	input.resource.repository_role == "editor"
	"resources:write" in input.subject.scopes
	project_matches
}

project_matches if {
	is_string(input.resource.project_id)
	input.resource.project_id != ""
	input.subject.project_id == input.resource.project_id
}
