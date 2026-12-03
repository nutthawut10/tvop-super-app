import re

file_path = 'app/routes.py'
with open(file_path, 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Update check_system_status
content = content.replace("current_user.role == 'admin'", "current_user.has_admin_access")

# 2. Update oil routes (has_oil_access)
oil_endpoints = [
    'oil_dashboard',
    'create_period', 'create_yearly_periods', 'delete_all_periods',
    'create_qr', 'edit_qr', 'delete_qr',
    'report_claim_status', 'export_claim_report', 'export_claim_report_pdf',
    'manage_periods', 'delete_period', 'edit_period',
    'manage_exemptions', 'add_exemption', 'delete_exemption'
]

user_endpoints = [
    'manage_users', 'add_user', 'delete_user', 'edit_user'
]

system_settings_endpoints = [
    'system_settings', 'update_system_status',
    'toggle_auto_login', 'toggle_auto_login_msad', 'update_sso_type',
    'toggle_domain_check', 'add_domain', 'toggle_domain', 'delete_domain'
]

# We need a more robust way to replace the checks since they share exactly the identical string
# if current_user.role != 'admin': -> replace based on the function they are in.
lines = content.split('\n')
new_lines = []
current_func = None

def get_replacement_for_func(func_name):
    if func_name == 'dashboard': # /admin/dashboard
        return "if not current_user.has_admin_access:"
    elif func_name in oil_endpoints:
        return "if not current_user.has_oil_access:"
    elif func_name in user_endpoints or func_name in system_settings_endpoints:
        return "if not current_user.is_superadmin:"
    elif func_name == 'user_history': # user history can be viewed by oil admins (oil history)
        return "if not current_user.has_oil_access:"
    return "if current_user.role != 'admin':"

for line in lines:
    strip_line = line.strip()
    if strip_line.startswith('def '):
        current_func = strip_line[4:].split('(')[0]
    
    if "current_user.role != 'admin':" in line:
        replacement = get_replacement_for_func(current_func)
        line = line.replace("if current_user.role != 'admin':", replacement)
    
    new_lines.append(line)

with open(file_path, 'w', encoding='utf-8') as f:
    f.write('\n'.join(new_lines))

print("Update completed.")
