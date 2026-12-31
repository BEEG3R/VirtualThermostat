import unittest

from test_failures import House


class RunLengthTests(unittest.TestCase):
    def house(self, a, b='70', **states):
        return House(**{'a1': a, 'a2': a, 'b1': b, **states})

    def set_a(self, house, value):
        house.states.update(a1=value, a2=value)

    def test_heat_starts_and_stops_half_a_degree_from_target(self):
        house = self.house('67.6')
        self.assertEqual(house.run(30), 0)
        self.set_a(house, '67.5')
        self.assertEqual(house.run(30), 30)
        self.set_a(house, '68.4')
        self.assertEqual(house.run(30), 30)
        self.set_a(house, '68.5')
        self.assertEqual(house.run(30), 0)
        self.set_a(house, '67.6')
        self.assertEqual(house.run(30), 0)

    def test_minimum_run_and_rest(self):
        house = self.house('60')
        house.run(1)
        self.set_a(house, '75')
        self.assertEqual(house.run(30), 14)
        house = self.house('60')
        house.run(20)
        self.set_a(house, '75')
        house.run(1)
        self.set_a(house, '60')
        self.assertEqual(house.run(30), 21)

    def test_off_mode_ignores_the_minimum_run(self):
        house = self.house('60')
        house.run(1)
        house.states['mode'] = 'Off'
        self.assertEqual(house.run(5), 0)

    def test_zone_below_target_joins_a_running_zone(self):
        house = self.house('67.9', b='60')
        house.run(2)
        self.assertEqual(house.states['relay_a'], 'on')

    def test_zone_joins_whatever_the_order(self):
        house = self.house('60', b='67.9')
        house.run(2)
        self.assertEqual(house.states['relay_b'], 'on')

    def test_zone_at_target_does_not_join(self):
        house = self.house('68', b='60')
        self.assertEqual(house.run(30), 0)

    def test_zone_does_not_join_a_dead_relay(self):
        house = self.house('67.9', b='60', relay_b='unavailable')
        house.dead_relays.add('relay_b')
        self.assertEqual(house.run(30), 0)

    def test_joining_respects_the_minimum_rest(self):
        house = self.house('60', b='60')
        house.run(20)
        self.set_a(house, '75')
        house.run(1)
        self.set_a(house, '67.9')
        self.assertEqual(house.run(20), 11)

    def test_failed_boiler_check_does_not_stop_heat(self):
        house = self.house('60', b='60')
        house.zones[1].heaters = None
        house.run(1)
        self.assertEqual(house.states['relay_a'], 'on')

    def test_restart_inside_the_gap_keeps_the_relay_as_it_was(self):
        for relay, minutes_on in (('on', 30), ('off', 0)):
            self.assertEqual(self.house('68.2', relay=relay).run(30), minutes_on)

    def test_missed_command_is_repeated_inside_the_gap(self):
        house = self.house('60')
        house.dead_relays.add('relay_a')
        house.run(3)
        self.set_a(house, '68.2')
        house.dead_relays.clear()
        self.assertEqual(house.run(5), 5)

    def test_never_heats_and_cools_a_zone_at_once(self):
        house = self.house('60', mode='Heat & Cool', cooler='off')
        house.zones[0].cooler_ids = ['cooler']
        house.zones[0].setup_coolers()
        house.run(1)
        for value in ('68.3', '75'):
            self.set_a(house, value)
            for _ in range(20):
                house.run(1)
                self.assertNotEqual((house.states['relay_a'], house.states['cooler']), ('on', 'on'))
        self.assertEqual(house.states['cooler'], 'on')


if __name__ == '__main__':
    unittest.main()
