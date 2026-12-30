import appdaemon.plugins.hass.hassapi as hass

TITLE = 'Virtual Thermostat'

class Alerts():
    '''
    Sends one alert when a problem starts, a reminder while it lasts, and a message when it clears.
    Messages are queued, and only sent by flush(), so that a slow or broken notification
    can never delay a heating decision.
    '''
    def __init__(self, api: hass.Hass, notify_target: str, repeat_seconds: float):
        self.api = api
        self.notify_target = notify_target
        self.repeat_seconds = repeat_seconds
        self.last_sent = {}
        self.queue = []
        return

    def update(self, key: str, is_active: bool, message: str, cleared_message: str, now: float):
        if is_active:
            if key not in self.last_sent or now - self.last_sent[key] >= self.repeat_seconds:
                self.last_sent[key] = now
                self.queue.append((key, message))
        elif key in self.last_sent:
            del self.last_sent[key]
            self.queue.append((key, cleared_message))
        return

    def flush(self):
        queue, self.queue = self.queue, []
        for key, message in queue:
            self.api.log('ALERT: {0}'.format(message))
            notification_id = 'virtual_thermostat_{0}'.format(key).replace('.', '_').replace(' ', '_').lower()
            shown = self.send('persistent_notification/create', message, notification_id=notification_id)
            reached_phone = self.send_to_phone(message)
            if not shown and not reached_phone:
                # Home Assistant is probably unreachable, so try again on the next check
                self.last_sent.pop(key, None)
        return

    def send_to_phone(self, message: str) -> bool:
        # Home Assistant has notify entities, which are messaged through notify.send_message,
        # and older notify actions, which are called directly. Both look like notify.my_phone.
        if self.api.get_state(self.notify_target) is not None:
            return self.send('notify/send_message', message, entity_id=self.notify_target)
        return self.send(self.notify_target.replace('.', '/'), message)

    def send(self, service: str, message: str, **kwargs) -> bool:
        try:
            result = self.api.call_service(service, title=TITLE, message=message, **kwargs)
            if isinstance(result, dict) and result.get('success') is False:
                self.api.log('Home Assistant refused an alert sent with {0}: {1}'.format(service, result.get('error')))
                return False
            return True
        except Exception as error:
            self.api.log('Could not send an alert with {0}: {1}'.format(service, error))
        return False
