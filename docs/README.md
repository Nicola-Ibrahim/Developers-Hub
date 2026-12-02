# Architecture documentation

This directory contains system architecture documentation for the Developers-Hub backend and the external systems it integrates with. Editable `.drawio` files are authoritative sources; adjacent SVG files are previews.

| View | Editable source | Preview | Scope |
| --- | --- | --- | --- |
| C4 Level 1 — System context | [draw.io](c4/system-context.drawio) | [SVG](c4/system-context.svg) | Users, backend, and external systems |
| C4 Level 2 — Containers | [draw.io](c4/containers.drawio) | [SVG](c4/containers.svg) | Backend runtime and external dependencies |
| C4 Level 3 — Backend components | [draw.io](diagrams/backend-components.drawio) | [SVG](diagrams/backend-components.svg) | API modules, persistence, runtime, and workers |
| AWS backend deployment | [draw.io](diagrams/aws-backend.drawio) | [SVG](diagrams/aws-backend.svg) | Optional hosting configuration |
| Provisioning lifecycle | [draw.io](diagrams/provisioning.drawio) | [SVG](diagrams/provisioning.svg) | Durable resource operations |
| CI and image publishing | [draw.io](diagrams/image-delivery.drawio) | [SVG](diagrams/image-delivery.svg) | Existing publishing workflow |

Edit `.drawio` sources and keep the exported SVG previews synchronized. The frontend is an external system in these views. Its implementation and diagrams are maintained in its own repository.

Supporting hosting illustrations are in [`images/`](images/). They provide context and do not define the current deployment contract. For Terraform and Ansible details see [infrastructure](../infrastructure/README.md).
