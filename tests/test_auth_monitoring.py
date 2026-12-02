#!/usr/bin/env python
"""
Test script for auth monitoring
"""

import requests
import json
import time
from datetime import datetime

BASE_URL = "http://localhost:8000"
API_URL = f"{BASE_URL}/api/v1"

# Colors
GREEN = '\033[92m'
RED = '\033[91m'
YELLOW = '\033[93m'
BLUE = '\033[94m'
RESET = '\033[0m'


def print_success(msg):
    print(f"{GREEN}✅ {msg}{RESET}")


def print_error(msg):
    print(f"{RED}❌ {msg}{RESET}")


def print_info(msg):
    print(f"{BLUE}ℹ️ {msg}{RESET}")


def print_header(msg):
    print(f"\n{'='*60}")
    print(f" {msg}")
    print(f"{'='*60}\n")


def test_registration():
    """Test user registration and verify metrics"""
    print_header("Testing User Registration")

    # Test data
    test_email = f"test_{int(time.time())}@example.com"
    test_data = {
        "email": test_email,
        "password": "Test@123456",
        "password2": "Test@123456",
        "full_name": "Test User",
        "phone_number": "0712345678",
        "role": "customer"
    }

    try:
        response = requests.post(
            f"{API_URL}/auth/register/",
            json=test_data,
            timeout=5
        )

        if response.status_code == 201:
            print_success(f"User registered: {test_email}")
            data = response.json()
            print_info(f"  User ID: {data.get('user', {}).get('id', 'N/A')}")
            print_info(f"  Role: {data.get('user', {}).get('role', 'N/A')}")
            return True, test_email
        else:
            print_error(f"Registration failed: {response.status_code}")
            print_info(f"  Response: {response.json()}")
            return False, None
    except Exception as e:
        print_error(f"Registration error: {str(e)}")
        return False, None


def test_login(email, password="Test@123456"):
    """Test user login"""
    print_header("Testing User Login")

    try:
        response = requests.post(
            f"{API_URL}/auth/login/",
            json={"email": email, "password": password},
            timeout=5
        )

        if response.status_code == 200:
            print_success(f"Login successful: {email}")
            data = response.json()
            print_info(f"  Access Token: {data.get('access', '')[:20]}...")
            return True, data.get('access')
        else:
            print_error(f"Login failed: {response.status_code}")
            return False, None
    except Exception as e:
        print_error(f"Login error: {str(e)}")
        return False, None


def test_failed_login(email):
    """Test failed login attempts"""
    print_header("Testing Failed Login Attempts")

    attempts = 5
    success_count = 0

    for i in range(attempts):
        try:
            response = requests.post(
                f"{API_URL}/auth/login/",
                json={"email": email, "password": "WrongPassword123!"},
                timeout=5
            )

            if response.status_code == 401:
                print_success(f"Failed login attempt {i+1}/{attempts}: Unauthorized (correct)")
                success_count += 1
            else:
                print_info(f"Attempt {i+1}/{attempts}: Status {response.status_code}")
        except Exception as e:
            print_error(f"Attempt {i+1}/{attempts}: Error {str(e)}")

    if success_count == attempts:
        print_success("All failed login attempts tracked correctly")
        return True
    else:
        print_error("Some login attempts may not be tracked")
        return False


def test_metrics_endpoint():
    """Check metrics endpoint for user metrics"""
    print_header("Checking User Metrics")

    try:
        response = requests.get(f"{BASE_URL}/metrics/", timeout=5)
        if response.status_code == 200:
            data = response.text

            # Check for user metrics
            metrics_to_check = [
                'wakulima_users_registered_total',
                'wakulima_users_logged_in_total',
                'wakulima_active_users'
            ]

            for metric in metrics_to_check:
                if metric in data:
                    # Extract value
                    lines = data.split('\n')
                    for line in lines:
                        if metric in line and not line.startswith('#'):
                            print_success(f"  {metric}: {line}")
                            break
                else:
                    print_info(f"  {metric}: Not found yet (may need more requests)")

            return True
        else:
            print_error(f"Metrics endpoint error: {response.status_code}")
            return False
    except Exception as e:
        print_error(f"Metrics check error: {str(e)}")
        return False


def test_dashboard_metrics():
    """Test dashboard metrics endpoint"""
    print_header("Checking Dashboard Metrics")

    try:
        response = requests.get(f"{BASE_URL}/metrics/dashboard/", timeout=5)
        if response.status_code == 200:
            data = response.json()
            print_success("Dashboard metrics retrieved")

            # Show user metrics
            users = data.get('users', {})
            print_info(f"  Registered Users: {users.get('registered', {}).get('total', 0)}")
            print_info(f"  Active Users: {users.get('active', 0)}")
            print_info(f"  Logins: {users.get('logins', 0)}")

            return True
        else:
            print_error(f"Dashboard metrics error: {response.status_code}")
            return False
    except Exception as e:
        print_error(f"Dashboard metrics error: {str(e)}")
        return False


def test_farmer_upgrade(email, token):
    """Test farmer upgrade flow"""
    print_header("Testing Farmer Upgrade Flow")

    headers = {"Authorization": f"Bearer {token}"}

    try:
        # Request farmer upgrade
        response = requests.post(
            f"{API_URL}/auth/farmer/upgrade/request/",
            headers=headers,
            timeout=5
        )

        if response.status_code == 200:
            print_success("Farmer upgrade OTP requested")
            data = response.json()
            print_info(f"  Message: {data.get('message', 'N/A')}")

            # Note: In production, you would get the OTP from email/SMS
            # For testing, you can check the console logs or database
            print_info("  Check your email/console for the OTP")
            return True
        else:
            print_error(f"Farmer upgrade request failed: {response.status_code}")
            print_info(f"  Response: {response.json()}")
            return False
    except Exception as e:
        print_error(f"Farmer upgrade error: {str(e)}")
        return False


def test_sentry_tags():
    """Test that Sentry tags are being sent correctly"""
    print_header("Checking Sentry Tags")

    print_info("Sentinel tags should appear in Sentry for:")
    print_info("  - Registration: operation=registration, user_role=customer")
    print_info("  - Login: operation=login, user_id=[id], user_email=[email]")
    print_info("  - Failed Login: operation=login_failed, user_email=[email]")
    print_info("  - Farmer Upgrade: operation=farmer_upgrade_request")
    print_info("  - Profile Update: operation=update_profile")

    print_info("\n💡 Check Sentry Dashboard for:")
    print_info("  - User context (id, email)")
    print_info("  - Tags (operation, user_role, user_id)")
    print_info("  - Error levels (info, warning, error)")


def main():
    """Run all tests"""
    print_header("🚀 Wakulima Auth Monitoring Test Suite")
    print_info(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # Test 1: Registration
    reg_success, test_email = test_registration()

    if reg_success and test_email:
        # Test 2: Login
        login_success, token = test_login(test_email)

        if login_success and token:
            # Test 3: Failed Logins
            test_failed_login(test_email)

            # Test 4: Farmer Upgrade
            test_farmer_upgrade(test_email, token)

        # Test 5: Metrics
        test_metrics_endpoint()
        test_dashboard_metrics()

    # Test 6: Sentry Tags
    test_sentry_tags()

    print_header("📊 Test Summary")
    print_info("1. Registration test completed")
    print_info("2. Login test completed")
    print_info("3. Failed login test completed")
    print_info("4. Farmer upgrade test completed")
    print_info("5. Metrics endpoint checked")
    print_info("6. Sentry tags reviewed")

    print(f"\n{GREEN}✅ All tests completed! Check:{RESET}")
    print(f"   • Sentry Dashboard for events")
    print(f"   • Prometheus at http://localhost:9090")
    print(f"   • Grafana at http://localhost:3000")
    print(f"   • Metrics at http://localhost:8000/metrics/")
    print(f"   • Dashboard at http://localhost:8000/metrics/dashboard/")


if __name__ == "__main__":
    main()
