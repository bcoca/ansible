# (c) 2015, Toshio Kuratomi <tkuratomi@ansible.com>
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

import re
from io import StringIO
from unittest.mock import MagicMock, call

import unittest
from ansible.errors import AnsibleError
from ansible.playbook.play_context import PlayContext
from ansible.plugins.connection import ConnectionBase
from ansible.utils.prompts import PromptHandler, PromptSpec, PromptState
from ansible.plugins.loader import become_loader


class NoOpConnection(ConnectionBase):

    @property
    def transport(self):
        """This method is never called by unit tests."""

    def _connect(self):
        """This method is never called by unit tests."""

    def exec_command(self):
        """This method is never called by unit tests."""

    def put_file(self):
        """This method is never called by unit tests."""

    def fetch_file(self):
        """This method is never called by unit tests."""

    def close(self):
        """This method is never called by unit tests."""


class TestConnectionBaseClass(unittest.TestCase):

    def setUp(self):
        self.play_context = PlayContext()
        self.play_context.prompt = (
            '[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: '
        )
        self.in_stream = StringIO()

    def tearDown(self):
        pass

    def test_subclass_error(self):
        class ConnectionModule1(ConnectionBase):
            pass
        with self.assertRaises(TypeError):
            ConnectionModule1()  # pylint: disable=abstract-class-instantiated

    def test_subclass_success(self):
        self.assertIsInstance(NoOpConnection(self.play_context, self.in_stream), NoOpConnection)

    def test_check_password_prompt(self):
        local = (
            b'[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: \n'
            b'BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq\n'
        )

        ssh_pipelining_vvvv = b"""
debug3: mux_master_read_cb: channel 1 packet type 0x10000002 len 251
debug2: process_mux_new_session: channel 1: request tty 0, X 1, agent 1, subsys 0, term "xterm-256color", cmd "/bin/sh -c 'sudo -H -S  -p "[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: " -u root /bin/sh -c '"'"'echo BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq; /bin/true'"'"' && sleep 0'", env 0
debug3: process_mux_new_session: got fds stdin 9, stdout 10, stderr 11
debug2: client_session2_setup: id 2
debug1: Sending command: /bin/sh -c 'sudo -H -S  -p "[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: " -u root /bin/sh -c '"'"'echo BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq; /bin/true'"'"' && sleep 0'
debug2: channel 2: request exec confirm 1
debug2: channel 2: rcvd ext data 67
[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: debug2: channel 2: written 67 to efd 11
BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq
debug3: receive packet: type 98
"""  # noqa

        ssh_nopipelining_vvvv = b"""
debug3: mux_master_read_cb: channel 1 packet type 0x10000002 len 251
debug2: process_mux_new_session: channel 1: request tty 1, X 1, agent 1, subsys 0, term "xterm-256color", cmd "/bin/sh -c 'sudo -H -S  -p "[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: " -u root /bin/sh -c '"'"'echo BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq; /bin/true'"'"' && sleep 0'", env 0
debug3: mux_client_request_session: session request sent
debug3: send packet: type 98
debug1: Sending command: /bin/sh -c 'sudo -H -S  -p "[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: " -u root /bin/sh -c '"'"'echo BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq; /bin/true'"'"' && sleep 0'
debug2: channel 2: request exec confirm 1
debug2: exec request accepted on channel 2
[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: debug3: receive packet: type 2
debug3: Received SSH2_MSG_IGNORE
debug3: Received SSH2_MSG_IGNORE

BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq
debug3: receive packet: type 98
"""  # noqa

        ssh_novvvv = (
            b'[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: \n'
            b'BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq\n'
        )

        dns_issue = (
            b'timeout waiting for privilege escalation password prompt:\n'
            b'sudo: sudo: unable to resolve host tcloud014\n'
            b'[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: \n'
            b'BECOME-SUCCESS-ouzmdnewuhucvuaabtjmweasarviygqq\n'
        )

        nothing = b''

        in_front = b"""
debug1: Sending command: /bin/sh -c 'sudo -H -S  -p "[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: " -u root /bin/sh -c '"'"'echo
"""

        c = NoOpConnection(self.play_context, self.in_stream)
        c.set_become_plugin(become_loader.get('sudo'))
        c.become.prompt = '[sudo via ansible, key=ouzmdnewuhucvuaabtjmweasarviygqq] password: '

        self.assertTrue(c.become.check_password_prompt(local))
        self.assertTrue(c.become.check_password_prompt(ssh_pipelining_vvvv))
        self.assertTrue(c.become.check_password_prompt(ssh_nopipelining_vvvv))
        self.assertTrue(c.become.check_password_prompt(ssh_novvvv))
        self.assertTrue(c.become.check_password_prompt(dns_issue))
        self.assertFalse(c.become.check_password_prompt(nothing))
        self.assertFalse(c.become.check_password_prompt(in_front))


class TestPromptHandler(unittest.TestCase):
    """Tests for the PromptHandler abstraction shared by connection plugins."""

    become_success_token = b'BECOME-SUCCESS-abcdefghijklmnopqrstuvxyz'

    def setUp(self):
        become = become_loader.get('sudo')
        become.prompt = 'foo'
        become.success = self.become_success_token.decode()
        become.fail = ('incorrect password',)
        become.missing = ('bad password',)
        become.set_options(direct={'become_pass': 'password'})
        # keep the error matching hermetic, the real methods apply i18n via dgettext
        become.check_incorrect_password = lambda b_output: b'incorrect password' in b_output
        become.check_missing_password = lambda b_output: b'bad password' in b_output
        self.become = become

    def _handler(self, **kwargs):
        conn = NoOpConnection(PlayContext(), StringIO())
        conn.set_become_plugin(self.become)
        return conn._create_prompt_handler(**kwargs)

    def test_examine_output_prompt(self):
        handler = self._handler()
        output, unprocessed = handler.examine_output(b'line 1\nline 2\nfoo\nline 3\nthis should be the remainder')

        self.assertEqual(output, b'line 1\nline 2\nline 3\n')
        self.assertEqual(unprocessed, b'this should be the remainder')
        self.assertTrue(handler.flags['prompt'])
        self.assertFalse(handler.flags['success'])
        self.assertFalse(handler.flags['fail'])
        self.assertFalse(handler.flags['missing'])

    def test_examine_output_prompt_without_trailing_newline(self):
        # prompts usually do not end with a newline; they must still be detected and suppressed
        handler = self._handler()
        output, unprocessed = handler.examine_output(b'line 1\nfoo')

        self.assertEqual(output, b'line 1\n')
        self.assertEqual(unprocessed, b'')
        self.assertTrue(handler.flags['prompt'])

    def test_examine_output_success(self):
        handler = self._handler()
        output, unprocessed = handler.examine_output(b'line 1\nline 2\n%s\nline 3\n' % self.become_success_token)

        self.assertEqual(output, b'line 1\nline 2\nline 3\n')
        self.assertEqual(unprocessed, b'')
        self.assertFalse(handler.flags['prompt'])
        self.assertTrue(handler.flags['success'])
        self.assertFalse(handler.flags['fail'])
        self.assertFalse(handler.flags['missing'])

    def test_examine_output_skip_pattern(self):
        # lines matching the skip pattern must not be examined (e.g. ssh debug lines)
        handler = self._handler(skip_pattern=re.compile(r'^debug\d+:'))
        output, unprocessed = handler.examine_output(b'line 1\nline 2\ndebug1: %s\nline 3\n' % self.become_success_token)

        self.assertEqual(output, b'line 1\nline 2\ndebug1: %s\nline 3\n' % self.become_success_token)
        self.assertEqual(unprocessed, b'')
        self.assertFalse(handler.flags['success'])

    def test_examine_output_incorrect_password(self):
        handler = self._handler()
        output, unprocessed = handler.examine_output(b'line 1\nline 2\nincorrect password\n')

        self.assertEqual(output, b'line 1\nline 2\nincorrect password\n')
        self.assertEqual(unprocessed, b'')
        self.assertFalse(handler.flags['prompt'])
        self.assertFalse(handler.flags['success'])
        self.assertTrue(handler.flags['fail'])
        self.assertFalse(handler.flags['missing'])

    def test_examine_output_missing_password(self):
        handler = self._handler()
        output, unprocessed = handler.examine_output(b'line 1\nbad password\n')

        self.assertEqual(output, b'line 1\nbad password\n')
        self.assertEqual(unprocessed, b'')
        self.assertFalse(handler.flags['prompt'])
        self.assertFalse(handler.flags['success'])
        self.assertFalse(handler.flags['fail'])
        self.assertTrue(handler.flags['missing'])

    def test_flags_only_usage_reassembly(self):
        # the local connection plugin accumulates raw output and uses only the flags;
        # a partial line fed back with the next chunk must only be examined once it is complete
        handler = self._handler()
        remainders = b''

        output, remainders = handler.examine_output(remainders + b'line 1\nincorr')
        self.assertEqual(output, b'line 1\n')
        self.assertFalse(handler.flags['fail'])

        output, remainders = handler.examine_output(remainders + b'ect password\n')
        self.assertEqual(output, b'incorrect password\n')
        self.assertEqual(remainders, b'')
        self.assertTrue(handler.flags['fail'])

    def test_reset(self):
        handler = self._handler()
        handler.examine_output(b'foo\n')
        self.assertTrue(handler.flags['prompt'])

        handler.reset()
        self.assertEqual(handler.flags, dict.fromkeys(PromptHandler.flag_names, False))

    def test_create_prompt_handler_factory(self):
        # any connection plugin can create a handler via the base class factory, which
        # negotiates the connection's login password prompt followed by the password
        # prompt negotiation of its become plugin
        conn = NoOpConnection(PlayContext(), StringIO())
        conn.set_become_plugin(self.become)

        sender = MagicMock()
        handler = conn._create_prompt_handler(
            skip_pattern=re.compile(r'^debug\d+:'), send_data=sender,
            login_prompt='login:',
        )
        self.assertIsInstance(handler, PromptHandler)
        self.assertIsNotNone(handler.skip_pattern)
        self.assertIs(handler.send_data, sender)
        self.assertEqual([spec.name for spec in handler.specs], ['login', 'sudo'])

    def test_become_get_prompt_spec(self):
        """The become plugin provides its password prompt negotiation to connection plugins."""
        spec = self.become.get_prompt_spec()

        self.assertIsNotNone(spec)
        self.assertEqual(spec.name, 'sudo')
        self.assertEqual(spec.prompt, 'foo')
        self.assertEqual(spec.success, self.become_success_token.decode())
        self.assertEqual(spec.fail, ('incorrect password',))
        self.assertEqual(spec.missing, ('bad password',))
        self.assertEqual(spec.check_prompt, self.become.check_password_prompt)
        self.assertEqual(spec.check_success, self.become.check_success)
        self.assertEqual(spec.check_fail, self.become.check_incorrect_password)
        self.assertEqual(spec.check_missing, self.become.check_missing_password)

    def test_become_get_prompt_spec_nothing_to_negotiate(self):
        """Without a prompt or success marker there is nothing for a connection to negotiate."""
        self.become.prompt = ''
        self.become.success = ''

        self.assertIsNone(self.become.get_prompt_spec())

    def test_begin_no_negotiation(self):
        handler = self._handler()
        handler.begin(negotiate=False)
        self.assertEqual(handler.state, PromptState.READY_TO_SEND)
        self.assertFalse(handler.negotiating)

    def test_begin_awaiting_prompt(self):
        handler = self._handler(send_data=MagicMock())
        handler.begin()
        self.assertEqual(handler.state, PromptState.AWAITING_PROMPT)
        self.assertTrue(handler.negotiating)

    def test_begin_awaiting_escalation(self):
        # no prompt defined, only a success marker
        self.become.prompt = ''
        handler = self._handler()
        handler.begin()
        self.assertEqual(handler.state, PromptState.AWAITING_ESCALATION)
        self.assertTrue(handler.negotiating)

    def test_send_password_on_prompt(self):
        # the connection plugin provides the password when the prompt is seen
        sender = MagicMock()
        handler = self._handler(send_data=sender)
        handler.begin()

        handler.flags['prompt'] = True
        handler.send_password('password')

        sender.assert_called_once_with(b'password\n')
        self.assertEqual(handler.state, PromptState.AWAITING_ESCALATION)
        self.assertFalse(handler.flags['prompt'])

    def test_advance_prompt_without_sender(self):
        handler = self._handler()
        handler.begin()

        handler.flags['prompt'] = True
        with self.assertRaises(AnsibleError):
            handler.advance()

    def test_advance_prompt_without_password(self):
        # an unanswered prompt means the connection did not provide the password
        handler = self._handler(send_data=MagicMock())
        handler.begin()

        handler.flags['prompt'] = True
        with self.assertRaises(AnsibleError) as context:
            handler.advance()

        self.assertIn('no password was provided', str(context.exception))

    def test_advance_success_without_password(self):
        # the escalation succeeded without needing the password
        handler = self._handler(send_data=MagicMock())
        handler.begin()

        handler.flags['success'] = True
        handler.advance()

        self.assertEqual(handler.state, PromptState.READY_TO_SEND)
        self.assertFalse(handler.negotiating)

    def test_advance_success_after_password(self):
        sender = MagicMock()
        handler = self._handler(send_data=sender)
        handler.begin()

        handler.flags['prompt'] = True
        handler.send_password('password')
        self.assertEqual(handler.state, PromptState.AWAITING_ESCALATION)

        handler.flags['success'] = True
        handler.advance()
        self.assertEqual(handler.state, PromptState.READY_TO_SEND)
        sender.assert_called_once_with(b'password\n')

    def test_advance_incorrect_password(self):
        handler = self._handler(send_data=MagicMock())
        handler.begin()

        handler.flags['prompt'] = True
        handler.send_password('password')

        handler.flags['fail'] = True
        with self.assertRaises(AnsibleError) as context:
            handler.advance()

        self.assertIn('Incorrect sudo password', str(context.exception))
        self.assertFalse(handler.flags['fail'])

    def test_advance_missing_password(self):
        handler = self._handler()
        handler.state = PromptState.AWAITING_ESCALATION

        handler.flags['missing'] = True
        with self.assertRaises(AnsibleError) as context:
            handler.advance()

        self.assertIn('Missing sudo password', str(context.exception))
        self.assertFalse(handler.flags['missing'])

    def test_advance_repeated_prompt(self):
        # a prompt repeating after the password was sent indicates an incorrect password
        handler = self._handler(send_data=MagicMock())
        handler.begin()

        handler.flags['prompt'] = True
        handler.send_password('password')

        handler.flags['prompt'] = True
        with self.assertRaises(AnsibleError) as context:
            handler.advance()

        self.assertIn('Duplicate sudo prompt encountered', str(context.exception))

    def test_send_password_duplicate_prompt(self):
        """A prompt repeating after the password was sent fails without sending it again."""
        sender = MagicMock()
        handler = self._handler(send_data=sender)
        handler.begin()

        handler.flags['prompt'] = True
        handler.send_password('password')

        handler.flags['prompt'] = True
        with self.assertRaises(AnsibleError) as context:
            handler.send_password('password')

        self.assertIn('Duplicate sudo prompt encountered', str(context.exception))
        sender.assert_called_once_with(b'password\n')

    def test_await_exit(self):
        """await_exit ends the negotiation, later flags and prompts are ignored."""
        sender = MagicMock()
        handler = self._handler(send_data=sender)
        handler.begin()
        self.assertTrue(handler.negotiating)

        handler.await_exit()

        self.assertEqual(handler.state, PromptState.AWAITING_EXIT)
        self.assertFalse(handler.negotiating)

        handler.flags['prompt'] = True
        handler.advance()

        self.assertEqual(handler.state, PromptState.AWAITING_EXIT)
        sender.assert_not_called()

    def test_advance_ignores_flags_when_not_negotiating(self):
        handler = self._handler()
        handler.begin(negotiate=False)

        handler.flags['prompt'] = True
        handler.flags['fail'] = True
        handler.advance()

        self.assertEqual(handler.state, PromptState.READY_TO_SEND)

    def test_spec_negotiation_before_become(self):
        """A login style spec (no success marker) completes once answered, then the
        become escalation is negotiated."""
        self.become.check_password_prompt = MagicMock(side_effect=lambda line: line.strip().startswith(b'PASSWORD:'))
        sender = MagicMock()
        handler = self._handler(send_data=sender, login_prompt='login:')
        handler.begin()
        self.assertEqual(handler.state, PromptState.AWAITING_PROMPT)

        # the login prompt is seen, the connection provides the input to answer it,
        # completing the spec immediately
        output, unprocessed = handler.examine_output(b'login: ')
        self.assertEqual(output, b'')
        self.assertTrue(handler.flags['prompt'])
        handler.send_password('sekret')
        handler.advance()
        self.assertEqual(sender.call_args_list, [call(b'sekret\n')])
        self.assertEqual(handler.state, PromptState.AWAITING_PROMPT)

        # the become prompt follows, answered from the plugin's password
        output, unprocessed = handler.examine_output(b'bar\nPASSWORD: ')
        self.assertEqual(output, b'bar\n')
        handler.send_password('password')
        handler.advance()
        self.assertEqual(sender.call_args_list, [call(b'sekret\n'), call(b'password\n')])
        self.assertEqual(handler.state, PromptState.AWAITING_ESCALATION)

        # and the escalation succeeds
        output, unprocessed = handler.examine_output(b'%s\n' % self.become_success_token)
        handler.advance()
        self.assertEqual(handler.state, PromptState.READY_TO_SEND)
        self.assertFalse(handler.negotiating)

    def test_spec_with_success_marker(self):
        """A spec with a success marker awaits the outcome after being answered."""
        sender = MagicMock()
        handler = PromptHandler(send_data=sender, specs=[PromptSpec(name='pin', prompt='PIN:', success='PIN-OK')])
        handler.begin()
        self.assertEqual(handler.state, PromptState.AWAITING_PROMPT)

        handler.examine_output(b'PIN: ')
        handler.send_password('1234')
        handler.advance()
        sender.assert_called_once_with(b'1234\n')
        self.assertEqual(handler.state, PromptState.AWAITING_ESCALATION)
        self.assertTrue(handler.negotiating)

        handler.examine_output(b'PIN-OK\n')
        handler.advance()
        self.assertEqual(handler.state, PromptState.READY_TO_SEND)

    def test_spec_promptless_with_success_marker(self):
        """A spec without a prompt but with a success marker only awaits the outcome."""
        handler = PromptHandler(specs=[PromptSpec(name='marker', prompt=None, success='READY')])
        handler.begin()
        self.assertEqual(handler.state, PromptState.AWAITING_ESCALATION)

        output, unprocessed = handler.examine_output(b'READY\n')
        self.assertEqual(output, b'')
        self.assertEqual(unprocessed, b'')
        handler.advance()
        self.assertEqual(handler.state, PromptState.READY_TO_SEND)

    def test_spec_repeated_prompt(self):
        handler = PromptHandler(send_data=MagicMock(), specs=[PromptSpec(name='pin', prompt='PIN:', success='PIN-OK')])
        handler.begin()

        handler.examine_output(b'PIN: ')
        handler.send_password('1234')
        handler.advance()

        # the prompt repeating after the answer indicates an incorrect response
        handler.examine_output(b'PIN: ')
        with self.assertRaises(AnsibleError) as context:
            handler.advance()

        self.assertIn('Duplicate pin prompt encountered', str(context.exception))

    def test_spec_only_without_become(self):
        """A handler without a become plugin must negotiate specs standalone, and keep
        examining output safely once the specs are exhausted."""
        sender = MagicMock()
        handler = PromptHandler(send_data=sender, specs=[PromptSpec(name='login', prompt='login:')])
        handler.begin()
        self.assertEqual(handler.state, PromptState.AWAITING_PROMPT)

        handler.examine_output(b'login: ')
        handler.send_password('sekret')
        handler.advance()
        sender.assert_called_once_with(b'sekret\n')
        self.assertEqual(handler.state, PromptState.READY_TO_SEND)

        # output examined after all challenges are done must pass through unchanged
        output, unprocessed = handler.examine_output(b'late output\n')
        self.assertEqual(output, b'late output\n')
        self.assertEqual(unprocessed, b'')

    def test_send_password_explicit(self):
        """An explicit response can be sent directly through the generic method."""
        sender = MagicMock()
        handler = self._handler(send_data=sender)
        handler.begin()

        handler.send_password('explicit')

        sender.assert_called_once_with(b'explicit\n')

    def test_stale_flags_do_not_leak_between_challenges(self):
        """Flags set while negotiating a challenge must not be evaluated against the next
        one, e.g. an error seen during the login phase must not blame the become phase."""
        sender = MagicMock()
        handler = PromptHandler(send_data=sender, specs=[
            PromptSpec(name='login', prompt='login:', fail=('Sorry',)),
            PromptSpec(name='pin', prompt='PIN:', success='DONE'),
        ])
        handler.begin()

        # the chunk contains the prompt and an error line for the current challenge,
        # the connection answers the prompt
        handler.examine_output(b'login: \nSorry, try again.\n')
        handler.send_password('pw1')
        handler.advance()

        # the login challenge was answered, the error flag must not fire against the next one
        sender.assert_called_once_with(b'pw1\n')
        self.assertEqual(handler.state, PromptState.AWAITING_PROMPT)
        self.assertEqual(handler.flags, dict.fromkeys(PromptHandler.flag_names, False))

    def test_empty_marker_hook_matches_nothing(self):
        """A check hook must not be consulted when its data field is unset, e.g. a success
        checker for an unset marker would otherwise match any line."""
        checker = MagicMock(return_value=True)
        handler = PromptHandler(
            send_data=MagicMock(),
            specs=[PromptSpec(name='marker', prompt=None, success=None, check_success=checker)],
        )
        handler.begin()

        output, unprocessed = handler.examine_output(b'unrelated output\n')

        self.assertEqual(output, b'unrelated output\n')
        self.assertFalse(handler.flags['success'])
        self.assertFalse(checker.called)

    def test_send_password_without_challenge(self):
        """Sending from the current challenge fails clearly when none is being negotiated."""
        handler = PromptHandler(send_data=MagicMock())
        handler.begin(negotiate=False)

        with self.assertRaises(AnsibleError) as context:
            handler.send_password()

        self.assertIn('no prompt being negotiated', str(context.exception))
