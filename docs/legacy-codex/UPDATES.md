# Foundation updates

The legacy boilerplate instructions and default administrator credentials were
removed. The supported setup is documented in the project `README.md` and uses
the committed `uv.lock` file.

Never script or document a shared default administrator password. Create each
administrator interactively with `manage.py createsuperuser` and enable MFA in
the production identity phase.

