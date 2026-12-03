import os
import jinja2

template_dir = os.path.join(os.getcwd(), 'app', 'templates')
env = jinja2.Environment(loader=jinja2.FileSystemLoader(template_dir))

# Add dummy filters/functions that are used in templates
def dummy_filter(val, *args): return val
env.filters['thaidate'] = dummy_filter
env.globals['csrf_token'] = lambda: "dummy_token"
env.globals['url_for'] = lambda endpoint, **values: f"/{endpoint}"
env.globals['current_user'] = lambda: None # Mock current_user

def check_template(filename):
    try:
        with open(os.path.join(template_dir, filename), 'r', encoding='utf-8') as f:
            src = f.read()
            env.parse(src)
        print(f"[OK] {filename}")
        return True
    except jinja2.TemplateSyntaxError as e:
        print(f"[ERROR] {filename}: {e} at line {e.lineno}")
        return False
    except Exception as e:
        print(f"[ERROR] {filename}: {e}")
        return False

print("Verifying templates:")
print("-" * 20)
valid = True
for f in os.listdir(template_dir):
    if f.endswith('.html'):
        if not check_template(f):
            valid = False 
            
if valid:
    print("\nAll templates passed syntax check.")
else:
    print("\nSome templates have errors.")
