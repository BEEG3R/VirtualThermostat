import appdaemon.plugins.hass.hassapi as hass

class Heater():
    def __init__(self, api: hass.Hass, id: str):
        self.api = api
        self.id = id
        # when the relay first failed to match what we asked for, or None if it matches
        self.mismatch_since = None
        state = self.api.get_state(self.id)
        self.api.log('Heater with id {0} has state: {1}'.format(self.id, state))
        return

    def turn_on(self):
        self.set_state('on')
        return
    
    def turn_off(self):
        self.set_state('off')
        return

    def set_state(self, wanted: str):
        # An unavailable relay matches neither state, so it's sent the command on every check
        # until it reports back that it has done what was asked.
        if self.api.get_state(self.id) == wanted:
            self.mismatch_since = None
            self.api.log('Skipped turning {0} Heater with id {1} because it\'s already {0}!'.format(wanted, self.id))
            return
        if self.mismatch_since is None:
            self.mismatch_since = self.api.get_timestamp()
        if wanted == 'on':
            self.api.turn_on(self.id)
        else:
            self.api.turn_off(self.id)
        self.api.log('Asked Heater with id {0} to turn {1}'.format(self.id, wanted))
        return

    def is_on(self) -> bool:
        return self.api.get_state(self.id) == 'on'

    def is_not_responding(self, now: float, grace: float) -> bool:
        return self.mismatch_since is not None and now - self.mismatch_since >= grace
