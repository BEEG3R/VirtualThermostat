import json
import os
import sys
import types
import unittest

# stand in for AppDaemon, so the tests run without it
hassapi = types.ModuleType('appdaemon.plugins.hass.hassapi')
hassapi.Hass = type('Hass', (), {})
for name in ('appdaemon', 'appdaemon.plugins', 'appdaemon.plugins.hass'):
    sys.modules[name] = types.ModuleType(name)
sys.modules['appdaemon.plugins.hass'].hassapi = hassapi
sys.modules['appdaemon.plugins.hass.hassapi'] = hassapi
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from main import VirtualThermostat

HOUR = 3600
START = 1000 * HOUR  # the top of a heating cycle


class House(VirtualThermostat):
    def __init__(self, relay='off', **states):
        self.now = START
        self.states = {'mode': 'Heat', 'target_a': '68', 'target_b': '68', 'a1': '70', 'a2': '70', 'b1': '60',
                       'relay_a': relay, 'relay_b': 'off', **states}
        self.heard = {}  # sensors not listed here were heard from just now
        self.template_works = True
        self.notify_works = True
        self.dead_relays = set()
        self.sent = []
        self.calls = []
        self.names = {}
        self.args = {'heat_mode': 'mode', 'poll_interval_seconds': 60, 'zones': [
            {'name': 'A', 'sensors': ['a1', 'a2'], 'heaters': ['relay_a'], 'coolers': [], 'target_temp': 'target_a'},
            {'name': 'B', 'sensors': ['b1'], 'heaters': ['relay_b'], 'coolers': [], 'target_temp': 'target_b'}]}
        self.initialize()

    def log(self, *args): pass
    def listen_state(self, *args): pass
    def run_every(self, *args): pass
    def get_timestamp(self): return self.now

    def get_state(self, id, attribute=None):
        return self.names.get(id) if attribute == 'friendly_name' else self.states.get(id)

    def turn_on(self, id): self.switch(id, 'on')
    def turn_off(self, id): self.switch(id, 'off')

    def switch(self, id, state):
        if id not in self.dead_relays:
            self.states[id] = state

    def render_template(self, template):
        if not self.template_works:
            return None
        return json.dumps([[id, self.heard.get(id, self.now)] for id in ('a1', 'a2', 'b1')])

    def call_service(self, service, **kwargs):
        if not self.notify_works:
            raise RuntimeError('no such service')
        if service == 'notify/notify':
            self.sent.append(kwargs['message'])
        self.calls.append((service, kwargs.get('entity_id')))

    def run(self, minutes):
        '''Checks every minute, and returns how many of those minutes relay A was on.'''
        on = 0
        for _ in range(minutes):
            self.check_all_zones({})
            on += self.states['relay_a'] == 'on'
            self.now += 60
        return on

    def alerts_about(self, text):
        return [message for message in self.sent if text in message]


class FailureTests(unittest.TestCase):
    def test_healthy_zones_follow_target_without_alerts(self):
        house = House(relay='on')
        self.assertEqual(house.run(60), 0)
        self.assertEqual(house.states['relay_b'], 'on')
        self.assertEqual(house.sent, [])

    def test_one_dead_sensor_is_skipped_and_alerted_once(self):
        house = House(a1='unavailable')
        self.assertEqual(house.run(60), 0)
        self.assertEqual(len(house.sent), 1)
        self.assertIn('a1', house.sent[0])

    def test_all_dead_gives_timed_heat(self):
        house = House(a1='unavailable', a2='unknown')
        house.run(60)
        self.assertEqual(house.run(24 * 60), 24 * 20)
        self.assertTrue(house.alerts_about('A has no working'))

    def test_brief_dropout_holds_relay_without_alert(self):
        for relay, minutes_on in (('on', 9), ('off', 0)):
            house = House(relay=relay, a1='unavailable', a2='unavailable')
            self.assertEqual(house.run(9), minutes_on)
            self.assertEqual(house.sent, [])

    def test_recovery_returns_to_normal(self):
        house = House(a1='unavailable', a2='unavailable')
        house.run(15)
        self.assertEqual(house.states['relay_a'], 'on')
        house.states.update(a1='70', a2='70')
        self.assertEqual(house.run(60), 0)
        self.assertTrue(house.alerts_about('Back to normal'))

    def test_frozen_sensor_is_ignored(self):
        house = House(a1='90', a2='60')
        house.heard['a1'] = START - 4 * HOUR
        self.assertEqual(house.run(10), 10)

    def test_frozen_zone_gets_timed_heat(self):
        house = House(a1='90', a2='90')
        house.heard.update(a1=START - 4 * HOUR, a2=START - 4 * HOUR)
        house.run(60)
        self.assertEqual(house.run(60), 20)

    def test_implausible_readings_are_ignored(self):
        for value in ('0', 'nan', 'inf', '200', None):
            self.assertEqual(House(a1=value).run(10), 0)

    def test_unavailable_target_uses_last_good(self):
        house = House()
        house.run(1)
        house.states.update(target_a='unavailable', a1='60', a2='60')
        self.assertEqual(house.run(20), 20)
        self.assertTrue(house.alerts_about('Using 68.0'))

    def test_target_never_seen_uses_fallback_after_grace(self):
        house = House(target_a='unavailable', a1='55', a2='55')
        self.assertEqual(house.run(20), 10)
        self.assertEqual(house.states['relay_b'], 'on')

    def test_unavailable_mode_uses_last_good(self):
        house = House(mode='Off', a1='50', a2='50')
        house.run(1)
        house.states['mode'] = 'unavailable'
        self.assertEqual(house.run(60), 0)

    def test_off_mode_stays_off_with_dead_sensors(self):
        house = House(relay='on', mode='Off', a1='unavailable', a2='unavailable')
        self.assertEqual(house.run(120), 0)

    def test_dead_relay_is_alerted(self):
        house = House(relay='unavailable', a1='50', a2='50')
        house.dead_relays.add('relay_a')
        house.run(20)
        self.assertEqual(len(house.alerts_about('not responding')), 1)
        house.dead_relays.clear()
        self.assertEqual(house.run(2), 2)
        self.assertTrue(house.alerts_about('is responding again'))

    def test_failed_age_check_keeps_heating_and_alerts(self):
        house = House(a1='60', a2='60')
        house.template_works = False
        self.assertEqual(house.run(20), 20)
        self.assertTrue(house.alerts_about('how old'))

    def test_broken_notifications_do_not_stop_heat(self):
        house = House(a1='unavailable', a2='60')
        house.notify_works = False
        self.assertEqual(house.run(30), 30)

    def test_alerts_reach_a_notify_entity_or_action(self):
        for states, expected in (({'notify.phone': 'unknown'}, ('notify/send_message', 'notify.phone')),
                                 ({}, ('notify/phone', None))):
            house = House(a1='unavailable', **states)
            house.alerts.notify_target = 'notify.phone'
            house.run(15)
            self.assertIn(expected, house.calls)

    def test_alerts_use_names_even_after_the_entity_loses_its_name(self):
        house = House()
        house.names['a1'] = 'West bedroom'
        house.run(1)
        house.names.clear()
        house.states['a1'] = 'unavailable'
        house.run(15)
        self.assertTrue(house.alerts_about('A sensor "West bedroom" has no reading'))

    def test_unsent_alert_is_retried(self):
        house = House(a1='unavailable')
        house.notify_works = False
        house.run(15)
        house.notify_works = True
        house.run(5)
        self.assertEqual(len(house.alerts_about('a1')), 1)

    def test_one_zone_crashing_does_not_stop_the_next(self):
        house = House()
        house.zones[0].sensors = None
        house.run(1)
        self.assertEqual(house.states['relay_b'], 'on')
        self.assertTrue(house.alerts_about('A heat check is failing'))

    def test_alert_repeats_while_problem_lasts(self):
        house = House(a1='unavailable')
        house.run(13 * 60)
        self.assertEqual(len(house.sent), 2)


if __name__ == '__main__':
    unittest.main()
