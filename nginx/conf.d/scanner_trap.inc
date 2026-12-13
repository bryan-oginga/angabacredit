# Included in every server block. Requests probing for secrets/exploits go to
# Django, whose IPBanMiddleware bans the IP and texts the operator. Without
# this, the SPA hosts would answer them with index.html and nothing would
# notice. Keep in step with SCANNER_PATH_RE in
# backend/lendpoint/middleware/ip_ban_middleware.py.
# (.inc, not .conf, so nginx.conf's conf.d/*.conf glob doesn't load it at
# http level.)
location ~* "(^|/)\.(env|git|svn|hg|aws|ssh|htaccess|htpasswd|ds_store)|\.(php\d?|asp|aspx|jsp|cgi|sql|bak|old|swp)$|\.sql\.gz$|wp-(login|admin|content|includes)|xmlrpc|phpmyadmin|/pma/|db\.sqlite3?|/backup\.(zip|tar|tgz|gz)|id_rsa|/actuator|/server-status|/cgi-bin/|/vendor/phpunit" {
    proxy_pass http://django_backend;
    include /etc/nginx/conf.d/proxy_params.conf;
}
