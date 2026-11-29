FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
ARG VITE_RUNTIME_UI=false
ARG VITE_RUNTIME_FAULTS=false
ENV VITE_RUNTIME_UI=$VITE_RUNTIME_UI VITE_RUNTIME_FAULTS=$VITE_RUNTIME_FAULTS
RUN npm run build

FROM nginx:1.27-alpine
ENV INTEGRATEX_BACKEND=backend:8000 \
    NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 \
    NGINX_ENVSUBST_FILTER="^(INTEGRATEX_BACKEND|NGINX_LOCAL_RESOLVERS)$"
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
