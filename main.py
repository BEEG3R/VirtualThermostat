import appdaemon.plugins.hass.hassapi as hass
import time
from zone import Zone
from sensor import Setting, get_last_heard
from heat_modes import HeatMode
from alerts import Alerts

class VirtualThermostat(hass.Hass):
    def initialize(self):
        self.log('Initializing VirtualThermostat...')
        # Get app-level configuration values
        self.heat_mode_id = self.args['heat_mode']
        self.setup_heat_mode_sensor()
        self.interval = self.args['poll_interval_seconds']
        self.log('Found Poll Interval of {0} seconds!'.format(self.interval))
        # Boiler run lengths. Every value is optional, see the README.
        self.heat_gap = float(self.args.get('heat_gap_degrees', 0.5))
        self.min_run = float(self.args.get('min_run_minutes', 15)) * 60
        self.min_rest = float(self.args.get('min_rest_minutes', 10)) * 60
        # Failure handling. Every value is optional, see the README.
        self.stale_after = float(self.args.get('stale_after_hours', 3)) * 3600
        self.grace = float(self.args.get('grace_minutes', 10)) * 60
        self.fallback_heat = float(self.args.get('fallback_heat_minutes', 20)) * 60
        self.fallback_cycle = float(self.args.get('fallback_cycle_minutes', 60)) * 60
        self.fallback_target = float(self.args.get('fallback_target_temp', 60))
        self.min_plausible = float(self.args.get('min_plausible_temp', 20))
        self.max_plausible = float(self.args.get('max_plausible_temp', 110))
        self.alerts = Alerts(self, self.args.get('notify_target', 'notify.notify'),
                             float(self.args.get('alert_repeat_hours', 12)) * 3600)
        self.last_heard_failing_since = None
        self.known_names = {}
        self.zones = []

        # setup all zones listed in the configuration file
        for zone in self.args['zones']:
            name = zone['name']
            sensors = zone['sensors']
            heaters = zone['heaters']
            coolers = zone['coolers']
            target_temp_id = zone['target_temp']
            zone_instance = Zone(self, name, self.heat_mode_sensor, sensors, heaters, coolers, target_temp_id)
            self.zones.append(zone_instance)
            zone_instance.setup_zone()
        
        # setup a callback for AppDaemon to call at the specified interval
        self.run_every(self.check_all_zones, "now", self.interval)
        self.log('Initialization of the VirtualThermostat is complete!')
        return
    
    def terminate(self):
        self.log('Terminating VirtualThermostat...')
        return

    def get_timestamp(self) -> float:
        # AppDaemon's get_now_ts() is hours off when its time zone differs from the system's,
        # which would hide frozen sensors. Home Assistant's timestamps are true UTC, like these.
        return time.time()

    def get_display_name(self, id: str) -> str:
        '''
        Returns the entity's name in Home Assistant. Falls back to the last name seen, because a
        failed entity can lose its name, and then to its id.
        '''
        name = self.get_state(id, attribute='friendly_name')
        if name:
            self.known_names[id] = str(name)
        return self.known_names.get(id, id)

    def check_all_zones(self, cb_args):
        '''
        AppDaemon callback to ask all zones to check their current temperature and act on it if necessary.
        '''
        self.log('Checking all zones...')
        now = self.get_timestamp()
        last_heard = self.read_last_heard(now)
        boiler_running = self.is_boiler_running()
        for zone in self.zones:
            # one zone failing must never stop the others from being checked
            error = None
            try:
                zone.check_temperature(now, last_heard, boiler_running)
            except Exception as e:
                error = e
                self.log('Checking zone {0} failed: {1!r}'.format(zone.name, e))
            self.alerts.update('zone_error_' + zone.name, error is not None,
                               'The {0} heat check is failing ({1!r}). Its heat may be stuck on or off.'.format(zone.name, error),
                               'The {0} heat check is working again.'.format(zone.name), now)
        self.alerts.update(self.heat_mode_id, self.heat_mode_sensor.is_missing(now, self.grace),
                           'The heat mode setting is unavailable. Using the last known mode, or Heat if there is none.',
                           'The heat mode setting is available again.', now)
        self.alerts.flush()
        return

    def is_boiler_running(self) -> bool:
        # any one zone's relay fires the boiler. Only used to group zones, so carry on without it.
        try:
            return any(zone.is_relay_on() for zone in self.zones)
        except Exception as e:
            self.log('Could not check whether the boiler is running: {0!r}'.format(e))
        return False

    def read_last_heard(self, now: float) -> dict:
        '''
        Without these times frozen sensors can't be detected, but unavailable ones still can.
        So on failure, carry on with none and send an alert if it keeps failing.
        '''
        last_heard = {}
        try:
            last_heard = get_last_heard(self, [id for zone in self.zones for id in zone.sensor_ids])
            self.last_heard_failing_since = None
        except Exception as e:
            self.log('Could not read when the sensors were last heard from: {0!r}'.format(e))
            if self.last_heard_failing_since is None:
                self.last_heard_failing_since = now
        failing = self.last_heard_failing_since is not None and now - self.last_heard_failing_since >= self.grace
        self.alerts.update('last_heard', failing,
                           'Cannot check how old the sensor readings are, so a frozen sensor would go unnoticed.',
                           'Checking the age of sensor readings is working again.', now)
        return last_heard

    def setup_heat_mode_sensor(self):
        self.heat_mode_sensor = Setting(self, self.heat_mode_id, HeatMode, HeatMode.HEAT)
        return
