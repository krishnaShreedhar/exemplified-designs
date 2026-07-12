FROM nginx:1.25-alpine

# The official nginx image automatically runs envsubst on every file in
# /etc/nginx/templates/ at container start, writing the result to
# /etc/nginx/conf.d/<filename-without-.template>.
# We use NGINX_ENVSUBST_FILTER to limit substitution to only our variables,
# which prevents nginx's own $host/$uri/$proxy_add_x_forwarded_for etc.
# from being blanked out.

COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY static/ /usr/share/nginx/html/

EXPOSE 80
