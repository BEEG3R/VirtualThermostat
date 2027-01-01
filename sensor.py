import json
import math
import appdaemon.plugins.hass.hassapi as hass

# Finds when each sensor was last heard from. ZHA only writes a new state when a reading
# changes, so a steady temperature looks silent. The other sensors on the same Zigbee device
# (humidity, battery...) are also proof of life. For those use last_updated and not
# last_reported, because polled entities bump last_reported even when the device is dead.
LAST_HEARD_TEMPLATE = '''
{%- set result = namespace(items=[]) -%}
{%- for id in __IDS__ -%}
  {%- set sensor = states[id] -%}
  {%- if sensor -%}
    {%- set heard = namespace(at=as_timestamp(sensor.last_reported | default(sensor.last_updated))) -%}
    {%- set device = device_id(id) -%}
    {%- for other_id in (device_entities(device) if device else []) -%}
      {%- set other = states[other_id] -%}
      {%- if other and other_id != id and other.domain in ['sensor', 'binary_sensor']
             and other.state not in ['unavailable', 'unknown'] -%}
        {%- set heard.at = [heard.at, as_timestamp(other.last_updated)] | max -%}
      {%- endif -%}
    {%- endfor -%}
    {%- set result.items = result.items + [[id, heard.at]] -%}
  {%- endif -%}
{%- endfor -%}
{{ result.items | tojson }}
'''

def get_last_heard(api: hass.Hass, ids) -> dict:
    '''
    Returns the timestamp each sensor was last heard from, keyed by entity id.
    Raises an exception if Home Assistant doesn't give a usable answer.
    '''
    result = api.render_template(LAST_HEARD_TEMPLATE.replace('__IDS__', json.dumps(list(ids))))
    if isinstance(result, str):
        result = json.loads(result)
    return {id: float(heard_at) for id, heard_at in result}

def parse_number(value) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('{0} is not a usable number'.format(value))
    return number

class Sensor():
    def __init__(self, api: hass.Hass, id: str):
        self.api = api
        self.id = id
        self.api.listen_state(self.on_value_change, self.id)
        return
    
    def on_value_change(self, entity, attribute, old, new, kwargs):
        self.api.log('Sensor with id {0} has new value of {1}'.format(self.id, new))
        return

    def get_current_value(self):
        return self.api.get_state(self.id)

class Setting(Sensor):
    '''
    A Home Assistant helper (target temperature or heat mode) that remembers its last good
    value, so the heat keeps working if the helper becomes unavailable.
    '''
    def __init__(self, api: hass.Hass, id: str, parse, default):
        super().__init__(api, id)
        self.parse = parse
        self.default = default
        self.last_good = None
        self.missing_since = None
        return

    def read(self, now: float, grace: float):
        '''
        Returns the current value, or the last good one. If there has never been a good value,
        returns None during the grace period and the default after it.
        '''
        try:
            self.last_good = self.parse(self.get_current_value())
            self.missing_since = None
            return self.last_good
        except (TypeError, ValueError):
            if self.missing_since is None:
                self.missing_since = now
        if self.last_good is not None:
            return self.last_good
        return self.default if self.is_missing(now, grace) else None

    def is_missing(self, now: float, grace: float) -> bool:
        return self.missing_since is not None and now - self.missing_since >= grace
