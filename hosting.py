class HostingMixin:
    def preview_instance_server_mods(self, instance_name):
        return self._server_mgr.preview_instance_server_mods(instance_name)

    def list_hosted_servers(self, linked_instance=None):
        return self._server_mgr.list_hosted_servers(linked_instance)

    def get_hosted_server(self, name):
        return self._server_mgr.get_hosted_server(name)

    def create_hosted_server(self, payload):
        if not self.is_server_creation_allowed():
            return {"ok": False, "error": "Function is currently restricted to a few users"}
        return self._server_mgr.create_hosted_server(payload)

    def save_hosted_server_settings(self, name, payload):
        return self._server_mgr.save_hosted_server_settings(name, payload)

    def sync_hosted_server_mods(self, name):
        return self._server_mgr.sync_hosted_server_mods(name)

    def toggle_hosted_server_mod(self, name, filename, include_mod):
        return self._server_mgr.toggle_hosted_server_mod(name, filename, include_mod)

    def start_hosted_server(self, name):
        return self._server_mgr.start_hosted_server(name)

    def stop_hosted_server(self, name, force=False):
        return self._server_mgr.stop_hosted_server(name, force)

    def backup_hosted_server(self, name):
        return self._server_mgr.backup_hosted_server(name)

    def list_hosted_server_backups(self, name):
        return self._server_mgr.list_hosted_server_backups(name)

    def restore_hosted_server_backup(self, name, filename):
        return self._server_mgr.restore_hosted_server_backup(name, filename)

    def send_server_command(self, name, cmd):
        return self._server_mgr.send_server_command(name, cmd)

    def get_hosted_server_logs(self, name):
        return self._server_mgr.get_hosted_server_logs(name)

    def delete_hosted_server(self, name):
        return self._server_mgr.delete_hosted_server(name)

    def open_hosted_server_folder(self, name):
        return self._server_mgr.open_hosted_server_folder(name)

    def copy_world_to_server(self, server_name, instance_name, world_name):
        return self._server_mgr.copy_world_to_server(server_name, instance_name, world_name)

    def get_playit_status(self, force_tunnels=False):
        return self._server_mgr.get_playit_status(force_tunnels)

    def download_playit(self):
        return self._server_mgr.download_playit()

    def start_playit(self):
        return self._server_mgr.start_playit()

    def stop_playit(self):
        return self._server_mgr.stop_playit()

    def create_playit_mc_tunnel(self, name="mc"):
        return self._server_mgr.create_playit_mc_tunnel(name)

    def playit_setup(self):
        return self._server_mgr.playit_setup()

    def playit_setup_cancel(self):
        return self._server_mgr.playit_setup_cancel()

    def playit_unlink(self):
        return self._server_mgr.playit_unlink()
