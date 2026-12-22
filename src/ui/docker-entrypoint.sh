#!/bin/sh
# Runtime environment variable injection for Vite-built SPA
# Replaces placeholder values in built JS/CSS with actual env var values

set -e

# Find all JS and CSS files in the nginx html directory
for file in /usr/share/nginx/html/assets/*.js /usr/share/nginx/html/assets/*.css; do
    [ -f "$file" ] || continue
    
    # Replace VITE_* placeholder patterns with actual environment values
    # Pattern: import.meta.env.VITE_* or process.env.VITE_* or window.__ENV__.VITE_*
    # We use a simple sed replacement for known VITE_ vars
    
    # Define the variables we want to inject
    for var in VITE_API_BASE_URL VITE_OIDC_AUTHORITY VITE_OIDC_CLIENT_ID; do
        value=$(printenv "$var" 2>/dev/null || echo "")
        if [ -n "$value" ]; then
            # Escape for sed
            escaped=$(printf '%s\n' "$value" | sed 's/[[\.*^$()+?{|\\]/\\&/g')
            sed -i "s|__${var}__|${escaped}|g" "$file" 2>/dev/null || true
        fi
    done
done

# Start nginx
exec nginx -g "daemon off;"