from django.utils import timezone
from .models import ConnectedDevice
from .utils import get_device_info


class DeviceTrackingMiddleware:
    """Middleware to track connected devices"""
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Track device connection for student pages
        if request.path.startswith('/exam/') or request.path.startswith('/test/') or request.path.startswith('/quiz/'):
            self.track_device_connection(request)
        
        response = self.get_response(request)
        return response

    def track_device_connection(self, request):
        """Track device connection"""
        try:
            device_info = get_device_info(request)
            
            # Get or create device record
            device, created = ConnectedDevice.objects.get_or_create(
                ip_address=device_info['ip_address'],
                defaults={
                    'device_name': device_info['device_name'],
                    'user_agent': device_info['user_agent'],
                    'status': 'connected',
                    'is_active': True
                }
            )
            
            # Update last activity
            if not created:
                device.last_activity = timezone.now()
                device.is_active = True
                device.save()
                
        except Exception as e:
            # Silently fail to avoid breaking the application
            print(f"Device tracking error: {e}")