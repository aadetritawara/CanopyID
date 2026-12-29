FROM node:26-alpine AS dev
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host"]

FROM dev AS build
RUN npm run build

# Serve the built files without Node or the Vite development server.
FROM nginx:1.31-alpine AS production
# Get security fixes released since the nginx image was built.
RUN apk upgrade --no-cache
COPY --from=build /app/dist /usr/share/nginx/html
