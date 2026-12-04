FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
ARG VITE_RUNTIME_UI=false
ARG VITE_RUNTIME_FAULTS=false
ARG VITE_STAGING_CLERK_PUBLISHABLE_KEY
ENV VITE_RUNTIME_UI=$VITE_RUNTIME_UI VITE_RUNTIME_FAULTS=$VITE_RUNTIME_FAULTS \
    VITE_STAGING_CLERK_PUBLISHABLE_KEY=$VITE_STAGING_CLERK_PUBLISHABLE_KEY
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
