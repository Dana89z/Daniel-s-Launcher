import threading

from app_log import swallowed as log_swallowed

from .shared_servers import SharedError, SharedServers


class SharedMixin:
    def _init_shared(self):
        self._shared = SharedServers(self)
        threading.Thread(target=self._shared_recover_safe, daemon=True).start()

    def _shared_recover_safe(self):
        try:
            self._shared.recover()
        except Exception:
            log_swallowed("Shared server recovery failed", expected=False)

    def _shared_call(self, fn, *args):
        try:
            return fn(*args)
        except SharedError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:
            log_swallowed("Shared server call failed", expected=False)
            return {"ok": False, "error": str(e)}

    def shared_list(self):
        return self._shared_call(self._shared.list)

    def shared_session(self):
        return self._shared._session_public()

    def shared_join(self, code):
        return self._shared_call(self._shared.join, code)

    def shared_remove(self, server_id):
        return self._shared_call(self._shared.remove, server_id)

    def shared_set_memory(self, server_id, memory_mb):
        return self._shared_call(self._shared.set_memory, server_id, memory_mb)

    def shared_host_start(self, server_id):
        return self._shared_call(self._shared.host_start, server_id)

    def shared_host_stop(self, server_id):
        return self._shared_call(self._shared.host_stop, server_id)

    def shared_retry_upload(self, server_id):
        return self._shared_call(self._shared.retry_upload, server_id)

    def shared_play(self, server_id):
        return self._shared_call(self._shared.play, server_id)

    def shared_owner_info(self, local_server):
        if not self.is_server_creation_allowed():
            return {"ok": False, "error": "Function is currently restricted to a few users"}
        return self._shared_call(lambda: {"ok": True, "shares": self._shared.host_records_for(local_server)})

    def shared_share(self, local_server, webhook_url, include_world=True):
        if not self.is_server_creation_allowed():
            return {"ok": False, "error": "Function is currently restricted to a few users"}
        return self._shared_call(self._shared.host_share, local_server, webhook_url, bool(include_world))

    def shared_publish(self, server_id, include_world=False):
        return self._shared_call(self._shared.host_publish, server_id, bool(include_world))

    def shared_pull_world(self, server_id):
        return self._shared_call(self._shared.host_pull_world, server_id)

    def shared_unshare(self, server_id):
        return self._shared_call(self._shared.host_unshare, server_id)
