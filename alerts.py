import appdaemon.plugins.hass.hassapi as hass

TITLE = 'Virtual Thermostat'

class Alerts():
    '''
    Sends one alert when a problem starts, a reminder while it lasts, and a message when it clears.
    Messages are queued, and only sent by flush(), so that a slow or broken notification
    can never delay a heating decision.
    '''
    def __init__(self, api: hass.Hass, notify_service: str, repeat_seconds: float):
        self.api = api
        self.notify_service = notify_service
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
            self.send('persistent_notification/create', message, notification_id=notification_id)
            self.send(self.notify_service, message)
        return

    def send(self, service: str, message: str, **kwargs):
        try:
            self.api.call_service(service, title=TITLE, message=message, **kwargs)
        except Exception as error:
            self.api.log('Could not send an alert with {0}: {1}'.format(service, error))
        return
