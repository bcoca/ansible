#
# (c) 2020 Red Hat Inc.
#
# This file is part of Ansible
#
# Ansible is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Ansible is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Ansible.  If not, see <http://www.gnu.org/licenses/>.

from __future__ import annotations

from io import StringIO

import unittest
from ansible.errors import AnsibleConnectionFailure, AnsibleError
from ansible.plugins.connection import local
from ansible.playbook.play_context import PlayContext
from ansible.plugins.loader import become_loader, connection_loader


class TestLocalConnectionClass(unittest.TestCase):

    def test_local_connection_module(self):
        play_context = PlayContext()
        play_context.prompt = (
            '[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: '
        )
        in_stream = StringIO()

        self.assertIsInstance(local.Connection(play_context, in_stream), local.Connection)

    def _become_connection(self, **conn_options):
        """Return a local connection with a sudo-like become plugin configured for prompt handling."""
        play_context = PlayContext()
        conn = connection_loader.get('local', play_context)

        become = become_loader.get('sudo')
        become.prompt = 'PASSWORD:'
        become.success = 'BECOME-SUCCESS-test'
        become.set_options(direct={'become_pass': 'sekret'})
        # mimic build_become_command having run, which enables become handling in exec_command
        become._id = 'test'
        conn.set_become_plugin(become)

        options = {'pipelining': False}
        options.update(conn_options)
        conn.set_options(direct=options)

        return conn, become

    def test_become_prompt_password_and_success(self):
        """A password prompt on stderr is answered, the success marker is detected,
        and the become preamble is stripped from the output."""
        conn, become = self._become_connection()

        cmd = (
            "printf 'PASSWORD: ' >&2; "
            "read -r s; "
            f"echo {become.success}; "
            'if [ "$s" = "sekret" ]; then echo PW-OK; fi; '
            'echo done'
        )

        rc, stdout, stderr = conn.exec_command(cmd)

        self.assertEqual(rc, 0)
        self.assertEqual(stdout, b'PW-OK\ndone\n')
        self.assertEqual(stderr, b'')

    def test_become_strip_preamble_disabled(self):
        """With become_strip_preamble disabled the become preamble is preserved in the output."""
        conn, become = self._become_connection(become_strip_preamble=False)

        cmd = f"printf 'PASSWORD: ' >&2; read -r s; echo {become.success}; echo after"

        rc, stdout, stderr = conn.exec_command(cmd)

        self.assertEqual(rc, 0)
        self.assertIn(become.success.encode(), stdout)
        self.assertIn(b'PASSWORD: ', stderr)

    def test_become_timeout(self):
        """A command that never reports the success marker fails with a timeout."""
        conn, become = self._become_connection(become_success_timeout=1)

        cmd = "printf 'PASSWORD: ' >&2; read -r s; echo waiting; sleep 3"

        with self.assertRaises(AnsibleConnectionFailure) as context:
            conn.exec_command(cmd)

        self.assertIn('Timed out', str(context.exception))

    def test_become_success_without_prompt_quiet_command(self):
        """Escalation succeeding without a password prompt must complete even when the
        command produces no further output within the become timeout."""
        conn, become = self._become_connection(become_success_timeout=1)

        # reports the success marker immediately, then stays quiet longer than the timeout
        cmd = f"echo {become.success}; sleep 2"

        rc, stdout, stderr = conn.exec_command(cmd)

        self.assertEqual(rc, 0)
        self.assertEqual(stdout, b'')

    def test_become_repeated_prompt(self):
        """A password prompt repeated after the password was sent fails without re-sending it."""
        conn, become = self._become_connection()

        cmd = "printf 'PASSWORD: ' >&2; read -r s; printf 'PASSWORD: ' >&2; read -r s2; echo done"

        with self.assertRaises(AnsibleError) as context:
            conn.exec_command(cmd)

        self.assertIn('Duplicate sudo prompt encountered', str(context.exception))

    def test_become_prompt_split_across_chunks(self):
        """A password prompt arriving in partial chunks is reassembled and answered."""
        conn, become = self._become_connection()

        cmd = f"printf 'PASS' >&2; sleep 0.2; printf 'WORD: ' >&2; read -r s; echo {become.success}; echo PW-OK"

        rc, stdout, stderr = conn.exec_command(cmd)

        self.assertEqual(rc, 0)
        self.assertEqual(stdout, b'PW-OK\n')
        self.assertEqual(stderr, b'')
