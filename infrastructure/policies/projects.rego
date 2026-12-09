package devops.projects

default allow := false

allow if {
	input.action in {"projects.create", "projects.admin.bootstrap"}
	input.subject.type == "system"
	input.subject.id == "00000000-0000-0000-0000-000000000000"
}

allow if {
	input.action == "projects.list"
	input.subject.type == "user"
	input.resource.project_id == null
}

allow if {
	input.action in {"projects.get", "projects.members.list"}
	input.subject.project_role in {"developer", "admin"}
	input.requested_project_id == null or input.resource.project_id == input.requested_project_id
	is_string(input.resource.project_id)
}

allow if {
	input.action in {"projects.members.manage", "projects.update"}
	input.subject.project_role == "admin"
	input.requested_project_id == null or input.resource.project_id == input.requested_project_id
	is_string(input.resource.project_id)
}
