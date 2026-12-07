from __future__ import annotations

import contextlib
import json
from io import StringIO
from multiprocessing.shared_memory import SharedMemory

import pytest

from ansible.cli._ssh_askpass import handle_prompt

HOST_KEY_PROMPT = (
    "The authenticity of host 'server (10.0.0.1)' can't be established.\n"
    "ECDSA key fingerprint is SHA256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.\n"
    "Are you sure you want to continue connecting (yes/no/[fingerprint])? "
)

IP_MISMATCH_PROMPT = (
    "Warning: the RSA host key for 'server' differs from the key for the IP address '10.0.0.1'\n"
    "Offending key for IP in /home/user/.ssh/known_hosts:1\n"
    "Matching host key in /home/user/.ssh/known_hosts:2\n"
    "Are you sure you want to continue connecting (yes/no)? "
)


def test_none(monkeypatch):
    monkeypatch.setenv('SSH_ASKPASS_PROMPT', 'none')
    stdout = StringIO()
    monkeypatch.setattr('sys.stdout', stdout)
    assert handle_prompt('some info message')
    assert stdout.getvalue() == ''


def test_confirm(monkeypatch):
    monkeypatch.setenv('SSH_ASKPASS_PROMPT', 'confirm')
    stdout = StringIO()
    monkeypatch.setattr('sys.stdout', stdout)
    assert handle_prompt(HOST_KEY_PROMPT)
    assert stdout.getvalue() == 'no'


@pytest.mark.parametrize('prompt', [HOST_KEY_PROMPT, IP_MISMATCH_PROMPT], ids=['host_key', 'ip_mismatch'])
def test_regex_fallback(monkeypatch, prompt):
    stdout = StringIO()
    monkeypatch.setattr('sys.stdout', stdout)
    assert handle_prompt(prompt)
    assert stdout.getvalue() == 'no'


@contextlib.contextmanager
def _shm_specs(monkeypatch, specs):
    """Expose the given serialized prompt specs through the SharedMemory the connection plugin would set up."""
    shm = SharedMemory(create=True, size=16384, track=False)
    data = json.dumps(specs).encode('utf-8')
    shm.buf[:len(data)] = bytearray(data)
    monkeypatch.setenv('_ANSIBLE_SSH_ASKPASS_SHM', shm.name)

    try:
        yield
    finally:
        shm.unlink()


def test_shm_matching_spec_answers(monkeypatch):
    stdout = StringIO()
    monkeypatch.setattr('sys.stdout', stdout)
    with _shm_specs(monkeypatch, [
        {'name': 'login', 'prompt': 'assword', 'response': 'sekret'},
    ]):
        assert handle_prompt("user@host's password: ")
    assert stdout.getvalue() == 'sekret'


def test_shm_first_matching_spec_wins(monkeypatch):
    stdout = StringIO()
    monkeypatch.setattr('sys.stdout', stdout)
    with _shm_specs(monkeypatch, [
        {'name': 'pkcs11', 'prompt': 'Enter PIN for', 'response': '1234'},
        {'name': 'login', 'prompt': 'assword', 'response': 'sekret'},
    ]):
        assert handle_prompt('Enter PIN for token 1: ')
        assert stdout.getvalue() == '1234'

        assert handle_prompt("user@host's password: ")
    assert stdout.getvalue() == '1234sekret'


def test_shm_no_matching_spec(monkeypatch):
    stdout = StringIO()
    monkeypatch.setattr('sys.stdout', stdout)
    with _shm_specs(monkeypatch, [
        {'name': 'login', 'prompt': 'assword', 'response': 'sekret'},
    ]):
        assert not handle_prompt('please confirm (yes/no): ')
    assert stdout.getvalue() == ''


def test_shm_promptless_spec_skipped(monkeypatch):
    stdout = StringIO()
    monkeypatch.setattr('sys.stdout', stdout)
    with _shm_specs(monkeypatch, [
        {'name': 'marker', 'prompt': None, 'response': 'unused'},
        {'name': 'login', 'prompt': 'assword', 'response': 'sekret'},
    ]):
        assert handle_prompt("user@host's password: ")
    assert stdout.getvalue() == 'sekret'
