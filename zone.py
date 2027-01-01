import appdaemon.plugins.hass.hassapi as hass
from heat_modes import HeatMode
from sensor import Sensor, Setting, parse_number
from heater import Heater
from cooler import Cooler

class Zone():
    def __init__(self, api: hass.Hass, name: str, heat_mode_sensor: Setting, sensors, heaters, coolers, target_temp_id: str):
        self.api = api
        self.name = name
        self.heat_mode_sensor = heat_mode_sensor
        self.sensor_ids = sensors
        self.heater_ids = heaters
        self.cooler_ids = coolers
        self.target_temp_id = target_temp_id

        self.sensors = []
        self.heaters = []
        self.coolers = []
        # treat the target temperature as a sensor, so that we get real-time updates
        # when it's value changes, but can also read it's value at any time.
        self.target_temp_sensor = None
        # when each sensor, and the zone as a whole, stopped giving good readings
        self.bad_since = {}
        self.no_reading_since = None
        # whether this zone is asking for heat, or None before the first check
        self.heating = None
        # when that last changed to follow the target, or None if no minimum time applies
        self.heating_changed_at = None
        return

    def setup_zone(self):
        self.api.log('Zone {0} setup starting...'.format(self.name))
        self.setup_sensors()
        self.setup_heaters()
        self.setup_coolers()
        self.setup_target_temp()
        self.api.log('Zone {0} setup is complete.'.format(self.name))
        return

    def setup_sensors(self):
        for id in self.sensor_ids:
            instance = Sensor(self.api, id)
            self.sensors.append(instance)
            self.api.log('Zone {0} sensor id {1}'.format(self.name, id))
        return

    def setup_heaters(self):
        for id in self.heater_ids:
            instance = Heater(self.api, id)
            self.heaters.append(instance)
            self.api.log('Zone {0} heater id {1}'.format(self.name, id))
        return
    
    def setup_coolers(self):
        for id in self.cooler_ids:
            instance = Cooler(self.api, id)
            self.coolers.append(instance)
            self.api.log('Zone {0} cooler id {1}'.format(self.name, id))
        return

    def setup_target_temp(self):
        self.target_temp_sensor = Setting(self.api, self.target_temp_id, parse_number, self.api.fallback_target)
        return

    def check_temperature(self, now: float, last_heard: dict, boiler_running: bool):
        '''
        Main logic loop to determine if a heater or cooler needs to be turned on.
        This averages the temperature of all trustworthy temp sensors in the zone, compares
        that average to the target temperature specified in Home Assistant, and based on the
        heating mode, toggles a heater or cooler to bring the sensor readings up to 
        (or down to) the target temperature. With no trustworthy sensors, it heats on a timer.
        boiler_running is whether any zone's relay was on when this round of checks started.
        '''
        if self.heating is None:
            # carry on with whatever the relays were doing before the app started
            self.heating = self.is_relay_on()
        mode = self.heat_mode_sensor.read(now, self.api.grace)
        if mode is None:
            self.api.log('Heat Mode is not known yet. Leaving {0} as it is.'.format(self.name))
            return
        if not self.should_continue_temp_check(mode):
            self.api.log('Current Heat Mode is {0}. Skipping {1} temperature check.'.format(mode, self.name))
            return
        readings = self.get_good_readings(now, last_heard)
        target_temp = self.target_temp_sensor.read(now, self.api.grace)
        if not readings:
            self.run_without_readings(mode, now)
        elif target_temp is None:
            self.api.log('Target for {0} is not known yet. Leaving it as it is.'.format(self.name))
        else:
            self.compare_to_target(mode, sum(readings) / len(readings), target_temp, now, boiler_running)
        self.update_alerts(mode, bool(readings), now)
        return

    def get_good_readings(self, now: float, last_heard: dict) -> list:
        readings = []
        for sensor in self.sensors:
            problem = None
            name = self.api.get_display_name(sensor.id)
            value = sensor.get_current_value()
            try:
                reading = parse_number(value)
                if not self.api.min_plausible <= reading <= self.api.max_plausible:
                    problem = 'reads an implausible {0}'.format(reading)
                elif sensor.id in last_heard and now - last_heard[sensor.id] > self.api.stale_after:
                    hours = (now - last_heard[sensor.id]) / 3600
                    problem = 'has been silent for {0:.1f} hours'.format(hours)
            except (TypeError, ValueError):
                problem = 'has no reading ({0})'.format(value)
            if problem is None:
                readings.append(reading)
                self.bad_since.pop(sensor.id, None)
            else:
                self.bad_since.setdefault(sensor.id, now)
                self.api.log('Ignoring sensor {0} because it {1}'.format(sensor.id, problem))
            self.api.alerts.update(sensor.id, problem is not None and now - self.bad_since[sensor.id] >= self.api.grace,
                                   '{0} sensor "{1}" {2}. Check its battery.'.format(self.name, name, problem),
                                   '{0} sensor "{1}" is working again.'.format(self.name, name), now)
        if readings:
            self.no_reading_since = None
        elif self.no_reading_since is None:
            self.no_reading_since = now
        return readings

    def has_lost_readings(self, now: float) -> bool:
        return self.no_reading_since is not None and now - self.no_reading_since >= self.api.grace

    def run_without_readings(self, mode: HeatMode, now: float):
        '''
        Holds everything as it is for the grace period, then heats for part of every cycle.
        The cycle follows the clock and not the start of the failure, so an app restart
        can't restart it and add extra heat.
        '''
        if not self.has_lost_readings(now):
            self.api.log('{0} has no good readings. Leaving it as it is for now.'.format(self.name))
            return
        self.toggle_coolers(False)
        if mode == HeatMode.HEAT or mode == HeatMode.HEATCOOL:
            enabled = now % self.api.fallback_cycle < self.api.fallback_heat
            self.api.log('{0} has no good readings. Timed heat is {1}.'.format(self.name, 'on' if enabled else 'off'))
            self.set_heaters(enabled)
        return

    def update_alerts(self, mode: HeatMode, has_readings: bool, now: float):
        heating = mode == HeatMode.HEAT or mode == HeatMode.HEATCOOL
        action = 'Heating {0:.0f} of every {1:.0f} minutes until one returns.'.format(
            self.api.fallback_heat / 60, self.api.fallback_cycle / 60) if heating else 'Cooling is off until one returns.'
        self.api.alerts.update('no_readings_' + self.name, not has_readings and self.has_lost_readings(now),
                               '{0} has no working temperature sensors. {1}'.format(self.name, action),
                               '{0} has a working temperature sensor again. Back to normal.'.format(self.name), now)
        self.api.alerts.update(self.target_temp_id, self.target_temp_sensor.is_missing(now, self.api.grace),
                               'The {0} target temperature is unavailable. Using {1}.'.format(
                                   self.name, self.target_temp_sensor.read(now, self.api.grace)),
                               'The {0} target temperature is available again.'.format(self.name), now)
        for heater in self.heaters:
            name = self.api.get_display_name(heater.id)
            self.api.alerts.update(heater.id, heater.is_not_responding(now, self.api.grace),
                                   'The {0} relay "{1}" is not responding. Its heat may be stuck on or off.'.format(self.name, name),
                                   'The {0} relay "{1}" is responding again.'.format(self.name, name), now)
        return

    def compare_to_target(self, mode: HeatMode, average: float, target_temp: float, now: float, boiler_running: bool):
        self.api.log('{0} has an average temp of {1} where target temp is {2}.'.format(self.name, average, target_temp))
        if mode == HeatMode.HEAT or mode == HeatMode.HEATCOOL:
            self.follow_target(average, target_temp, now, boiler_running)
        if mode == HeatMode.COOL or mode == HeatMode.HEATCOOL:
            # heat runs a little past the target, so never cool against it
            if average < target_temp or self.heating:
                self.toggle_coolers(False)
            elif average > target_temp:
                self.toggle_coolers(True)
        return

    def follow_target(self, average: float, target_temp: float, now: float, boiler_running: bool):
        '''
        Any one zone fires the whole boiler, so this aims for fewer, longer runs. Heat starts a
        little below the target and stops a little above it, with a minimum time for each.
        A zone that is already below its target joins in early if the boiler is running anyway.
        '''
        wanted = self.heating
        if average <= target_temp - self.api.heat_gap:
            wanted = True
        elif average >= target_temp + self.api.heat_gap:
            wanted = False
        elif average < target_temp and boiler_running:
            wanted = True

        changed_at = self.heating_changed_at
        if wanted != self.heating:
            minimum = self.api.min_run if self.heating else self.api.min_rest
            if changed_at is not None and now - changed_at < minimum:
                self.api.log('{0} is staying {1} until its minimum time is up.'.format(self.name, 'on' if self.heating else 'off'))
                wanted = self.heating
            else:
                self.api.log('{0} is turning its heat {1}.'.format(self.name, 'on' if wanted else 'off'))
                changed_at = now
        self.set_heaters(wanted, changed_at)
        return

    def is_relay_on(self) -> bool:
        return any(heater.is_on() for heater in self.heaters)

    def set_heaters(self, enabled: bool, changed_at: float = None):
        # sent on every check, so that a relay that missed a command gets it again
        self.heating = enabled
        self.heating_changed_at = changed_at
        for heater in self.heaters:
            if enabled:
                heater.turn_on()
                continue
            heater.turn_off()
        return

    def toggle_coolers(self, enabled: bool):
        self.api.log('{0} is {1} the target temperature. Turning {2} all coolers in this zone.'.format(self.name, 'above' if enabled else 'below', 'on' if enabled else 'off'))
        for cooler in self.coolers:
            if enabled:
                cooler.turn_on()
                continue
            cooler.turn_off()
        return

    def should_continue_temp_check(self, current_heat_mode: HeatMode) -> bool:
        if current_heat_mode == HeatMode.OFF:
            self.set_heaters(False)
            self.toggle_coolers(False)
            return False
        if current_heat_mode == HeatMode.HEAT:
            self.toggle_coolers(False)
        if current_heat_mode == HeatMode.COOL:
            self.set_heaters(False)
        return True
