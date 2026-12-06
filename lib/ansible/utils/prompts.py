# Copyright: Contributors to the Ansible project
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
"""Utilities for handling interactive prompts in connection plugins."""

from __future__ import annotations

import dataclasses
import enum
import re
import typing as _t

from ansible.errors import AnsibleError
from ansible.module_utils.common.text.converters import to_bytes, to_text
from ansible.utils.display import Display

if _t.TYPE_CHECKING:
    import collections.abc as c

display = Display()

__all__ = ['PromptHandler', 'PromptSpec', 'PromptState']


@dataclasses.dataclass(frozen=True)
class PromptSpec:
    """
    Definition of a prompt to negotiate: how to recognize it, how to answer it and how to
    detect the outcome. Specs are data, so they can also be serialized for out of band
    prompt handling, e.g. SSH_ASKPASS.
    """

    name: str                                     # identifies the prompt in errors and debug output
    prompt: str | bytes | None = None             # the prompt text to match
    success: str | bytes | None = None            # success marker; when unset the negotiation completes once answered
    fail: tuple[str | bytes, ...] = ()            # messages indicating an incorrect answer
    missing: tuple[str | bytes, ...] = ()         # messages indicating a required answer was not provided
    check_prompt: c.Callable[[bytes], bool] | None = None    # overrides the prompt matching
    check_success: c.Callable[[bytes], bool] | None = None   # overrides the success matching
    check_fail: c.Callable[[bytes], bool] | None = None      # overrides the incorrect answer matching
    check_missing: c.Callable[[bytes], bool] | None = None   # overrides the missing answer matching


class PromptState(enum.StrEnum):
    """States of prompt negotiation driven by :class:`PromptHandler`."""

    AWAITING_PROMPT = 'awaiting_prompt'
    AWAITING_ESCALATION = 'awaiting_escalation'
    READY_TO_SEND = 'ready_to_send'
    AWAITING_EXIT = 'awaiting_exit'


class PromptHandler:
    """
    Handles negotiation of interactive prompts such as passwords.

    Examines output from a connection for prompt text, success markers and error
    messages defined by :class:`PromptSpec` entries, and drives the state machine
    that sends responses and detects success or failure.

    Each :class:`PromptSpec` in ``specs`` is negotiated in order, for example a login
    password prompt followed by privilege escalation. The connection plugin is
    responsible for building the specs, typically from its ``become`` plugin, and for
    providing the password to answer a prompt when it is seen.
    """

    flag_names = ('prompt', 'success', 'fail', 'missing')

    def __init__(self, specs: c.Sequence[PromptSpec] = (),
                 skip_pattern: re.Pattern[str] | None = None,
                 send_data: c.Callable[[bytes], None] | None = None) -> None:
        """
        :param specs: the prompt specifications to negotiate, in order
        :param skip_pattern: optional regex, lines it matches are ignored
        :param send_data: callback invoked with the data to write to the process, e.g. its stdin
        """
        self.specs = tuple(specs)
        self.skip_pattern = skip_pattern
        self.send_data = send_data
        self.reset()

    def reset(self) -> None:
        """Reset all flags and return the state machine to its non-negotiating state."""
        self.flags: dict[str, bool] = dict.fromkeys(self.flag_names, False)
        self.state = PromptState.READY_TO_SEND
        self._spec_index = 0

    def begin(self, negotiate: bool = True) -> None:
        """Reset flags and set the initial state.

        :param negotiate: When ``True`` enter the first challenge that has a prompt
            or success marker to negotiate; when ``False`` remain in
            :attr:`PromptState.READY_TO_SEND` without negotiating.
        """
        self.reset()

        if negotiate:
            self._enter_challenge()

    def await_exit(self) -> None:
        """Stop prompt negotiation and await the exit of the process."""
        self.state = PromptState.AWAITING_EXIT

    @property
    def negotiating(self) -> bool:
        """Whether a prompt challenge is currently being negotiated."""
        return self.state in (PromptState.AWAITING_PROMPT, PromptState.AWAITING_ESCALATION)

    @property
    def _spec(self) -> PromptSpec | None:
        """The prompt spec currently being negotiated, if any."""
        if self._spec_index < len(self.specs):
            return self.specs[self._spec_index]
        return None

    def _enter_challenge(self) -> None:
        """Move to the next pending challenge and update the state accordingly."""
        while (spec := self._spec) is not None:
            if spec.prompt:
                self.state = PromptState.AWAITING_PROMPT
                display.debug(f'Initial state: {self.state}: {to_text(spec.prompt)}')
                return
            if spec.success:
                self.state = PromptState.AWAITING_ESCALATION
                display.debug(f'Initial state: {self.state}: {to_text(spec.success)}')
                return
            # nothing to negotiate for this spec, skip to the next
            self._spec_index += 1

        self.state = PromptState.READY_TO_SEND

    def send_password(self, password: str | bytes | None = None) -> None:
        """
        Send a password, or other prompt response, to the process.

        The password is provided by the connection plugin when the prompt is seen; it is
        only used transiently to answer the prompt, the handler does not retain secrets.

        :raises AnsibleError: When no prompt is being awaited, the prompt for the current
            challenge was already answered, or no password was provided to answer it with.
        """
        if self.send_data is None:
            raise AnsibleError('A prompt was seen but no data sender was configured')

        if self.state == PromptState.AWAITING_ESCALATION:
            # the prompt for the current challenge was already answered, a repeated one
            # indicates the answer was incorrect
            raise AnsibleError(f'Duplicate {self._challenge_name} prompt encountered')

        if self.state != PromptState.AWAITING_PROMPT:
            raise AnsibleError('There is no prompt being negotiated')

        if password is None:
            raise AnsibleError(f'A {self._challenge_name} prompt was seen but no password was provided')

        display.debug('Sending password in response to prompt')

        self.send_data(to_bytes(password, errors='surrogate_or_strict') + b'\n')

        # the prompt was answered, await the outcome of the challenge
        self.flags['prompt'] = False

        if (spec := self._spec) is not None and not spec.success:
            # no success marker to await, the negotiation is complete
            self._complete_challenge()
        else:
            self.state = PromptState.AWAITING_ESCALATION

    def _complete_challenge(self) -> None:
        """Mark the current challenge as successfully negotiated and move to the next one."""
        # every flag was set while the completed challenge was the current one, they do
        # not apply to the challenge being moved to
        self.flags = dict.fromkeys(self.flag_names, False)
        if self._spec is not None:
            self._spec_index += 1
            self._enter_challenge()
        else:
            self.state = PromptState.READY_TO_SEND

    @property
    def _challenge_name(self) -> str:
        """Name of the challenge currently being negotiated, used in error messages."""
        if (spec := self._spec) is not None:
            return spec.name
        return 'prompt'

    def _check_prompt(self, b_line: bytes) -> bool:
        # the data fields also drive the state selection, a hook only customizes matching
        if (spec := self._spec) is None or not spec.prompt:
            return False
        if spec.check_prompt is not None:
            return spec.check_prompt(b_line)
        return b_line.strip().startswith(to_bytes(spec.prompt).strip())

    def _check_success(self, b_line: bytes) -> bool:
        if (spec := self._spec) is None or not spec.success:
            return False
        if spec.check_success is not None:
            return spec.check_success(b_line)
        return to_bytes(spec.success) in b_line.rstrip()

    def _check_error(self, b_line: bytes) -> bool:
        if (spec := self._spec) is None or not spec.fail:
            return False
        if spec.check_fail is not None:
            return spec.check_fail(b_line)
        return any(to_bytes(fail) in b_line for fail in spec.fail)

    def _check_missing(self, b_line: bytes) -> bool:
        if (spec := self._spec) is None or not spec.missing:
            return False
        if spec.check_missing is not None:
            return spec.check_missing(b_line)
        return any(to_bytes(missing) in b_line for missing in spec.missing)

    def advance(self) -> None:
        """Advance the state machine based on the flags set by :meth:`examine_output`.

        :raises AnsibleError: When a prompt negotiation failed (incorrect or missing
            password, or a repeated prompt indicating failure).
        """
        # the walk below intentionally falls through, once a challenge is answered or its
        # success is seen the next one must be evaluated in the same step, since its
        # prompt may have already been seen alongside the previous outcome
        while self.negotiating:
            if self.state == PromptState.AWAITING_PROMPT:
                if self.flags['prompt']:
                    # the connection plugin answers the prompt before advancing; an
                    # unanswered prompt means no password was provided for it
                    self.send_password()
                elif self.flags['success']:
                    # the challenge succeeded without needing an answer
                    self._complete_challenge()
                elif self.flags['fail']:
                    # a challenge may fail before or instead of prompting, e.g. a denied login
                    display.vvv('Prompt negotiation failed')
                    self.flags['fail'] = False
                    raise AnsibleError(f'Incorrect {self._challenge_name} password')
                elif self.flags['missing']:
                    display.vvv('Prompt negotiation requires a response')
                    self.flags['missing'] = False
                    raise AnsibleError(f'Missing {self._challenge_name} password')
                else:
                    break
            else:
                if self.flags['success']:
                    display.vvv('Escalation succeeded')
                    self._complete_challenge()
                elif self.flags['fail']:
                    display.vvv('Escalation failed')
                    self.flags['fail'] = False
                    raise AnsibleError(f'Incorrect {self._challenge_name} password')
                elif self.flags['missing']:
                    display.vvv('Escalation requires password')
                    self.flags['missing'] = False
                    raise AnsibleError(f'Missing {self._challenge_name} password')
                elif self.flags['prompt']:
                    # This shouldn't happen, because we should see the "Sorry,
                    # try again" message first.
                    display.vvv('Escalation prompt repeated')
                    self.flags['prompt'] = False
                    raise AnsibleError(f'Duplicate {self._challenge_name} prompt encountered')
                else:
                    break

    def examine_output(self, chunk: bytes) -> tuple[bytes, bytes]:
        """Examine a chunk of output for prompts, success markers and error messages.

        Updates :attr:`flags` when a prompt, success marker, or error message is
        detected. Prompt and success lines are removed from the returned output.

        :param chunk: Raw output bytes to examine.
        :returns: Tuple of ``(processed_chunk, remainder)`` where ``processed_chunk``
            is the output with prompt/success lines removed and ``remainder`` is any
            incomplete trailing line to prepend to the next chunk.
        """
        output = []

        for b_line in chunk.splitlines(True):
            display_line = to_text(b_line, errors='surrogate_or_strict').rstrip('\r\n')
            suppress_output = False

            msg = ''
            if self.skip_pattern is not None and self.skip_pattern.match(display_line):
                # skip lines matching the skip pattern to avoid false matches (i.e ssh debug output)
                pass
            elif self._check_prompt(b_line):
                msg = "prompt"
                suppress_output = True
            elif self._check_success(b_line):
                msg = "success"
                suppress_output = True
            elif self._check_error(b_line):
                msg = "fail"
            elif self._check_missing(b_line):
                msg = "missing"

            if msg:
                self.flags[msg] = True
                display.debug(f'{msg}: {display_line}')

            if not suppress_output:
                output.append(b_line)

        # The chunk we read was most likely a series of complete lines, but just
        # in case the last line was incomplete (and not a prompt, which we would
        # have removed from the output), we retain it to be processed with the
        # next chunk.
        remainder = b''
        if output and not output[-1].endswith(b'\n'):
            remainder = output[-1]
            output = output[:-1]

        return b''.join(output), remainder
