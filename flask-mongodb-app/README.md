# Flask MongoDB Application - Kubernetes Deployment

This project demonstrates deploying a Python Flask application with MongoDB on a Kubernetes cluster using Minikube.

## Project Structure

```
flask-mongodb-app/
├── app.py                 # Flask application
├── requirements.txt       # Python dependencies
├── Dockerfile            # Docker image configuration
├── README.md             # This file
└── k8s/                  # Kubernetes manifests
    ├── mongodb-secret.yaml
    ├── mongodb-pv-pvc.yaml
    ├── mongodb-statefulset.yaml
    ├── mongodb-service.yaml
    ├── flask-deployment.yaml
    ├── flask-service.yaml
    └── flask-hpa.yaml
```

## Prerequisites

- Docker installed
- Minikube installed
- kubectl configured

## Building and Pushing Docker Image

### Build the Docker Image

Since we're using Minikube, we can build the image directly in Minikube's Docker environment:

```bash
# Point your terminal to use Minikube's Docker daemon
eval $(minikube docker-env)

# Build the image
docker build -t flask-mongodb-app:latest .
```

### Pushing to a Container Registry (Optional)

If you want to push to Docker Hub or another registry:

```bash
# Tag the image
docker tag flask-mongodb-app:latest yourusername/flask-mongodb-app:latest

# Login to Docker Hub
docker login

# Push the image
docker push yourusername/flask-mongodb-app:latest
```

Note: If pushing to a registry, update the image name in `k8s/flask-deployment.yaml` and remove `imagePullPolicy: Never`.

## Deployment Steps

### 1. Start Minikube

```bash
minikube start
```

### 2. Enable Metrics Server (required for HPA)

```bash
minikube addons enable metrics-server
```

### 3. Build Docker Image in Minikube

```bash
eval $(minikube docker-env)
docker build -t flask-mongodb-app:latest .
```

### 4. Deploy to Kubernetes

Apply the manifests in this order:

```bash
# Create the secret first (MongoDB needs credentials)
kubectl apply -f k8s/mongodb-secret.yaml

# Create persistent volume and claim
kubectl apply -f k8s/mongodb-pv-pvc.yaml

# Deploy MongoDB
kubectl apply -f k8s/mongodb-statefulset.yaml
kubectl apply -f k8s/mongodb-service.yaml

# Wait for MongoDB to be ready
kubectl wait --for=condition=ready pod -l app=mongodb --timeout=120s

# Deploy Flask application
kubectl apply -f k8s/flask-deployment.yaml
kubectl apply -f k8s/flask-service.yaml

# Setup autoscaling
kubectl apply -f k8s/flask-hpa.yaml
```

### 5. Access the Application

```bash
# Get the URL
minikube service flask-service --url
```

Or use port forwarding:

```bash
kubectl port-forward service/flask-service 5000:5000
```

Then access http://localhost:5000

## Testing the Application

### Test endpoints with curl:

```bash
# Get welcome message
curl http://<minikube-ip>:30000/

# Insert data
curl -X POST -H "Content-Type: application/json" -d '{"name":"test","value":"123"}' http://<minikube-ip>:30000/data

# Retrieve data
curl http://<minikube-ip>:30000/data
```

## DNS Resolution in Kubernetes

### How it Works

Kubernetes has a built-in DNS service (CoreDNS) that provides DNS resolution for services and pods within the cluster. When we create a Service, Kubernetes automatically creates a DNS entry for it.

### Service Discovery

In our setup, the Flask application connects to MongoDB using the service name `mongodb-service`. Here's how it works:

1. When `mongodb-service` is created, CoreDNS creates a DNS record for it
2. The fully qualified domain name (FQDN) is: `mongodb-service.default.svc.cluster.local`
3. Within the same namespace, pods can simply use `mongodb-service` as the hostname
4. CoreDNS resolves this to the ClusterIP of the MongoDB service
5. The service then routes traffic to the MongoDB pod

### Connection String

In our Flask deployment, we use:
```
mongodb://admin:password123@mongodb-service:27017/?authSource=admin
```

The `mongodb-service` hostname gets resolved by Kubernetes DNS to the MongoDB pod's IP address. This abstraction means our application doesn't need to know the actual IP of the MongoDB pod - it just uses the service name.

### DNS Resolution Flow

```
Flask Pod -> DNS Query (mongodb-service) -> CoreDNS -> ClusterIP -> MongoDB Pod
```

## Resource Requests and Limits

### What are they?

**Requests**: The minimum amount of resources a container needs. The scheduler uses this to decide which node to place the pod on.

**Limits**: The maximum amount of resources a container can use. If a container exceeds this, it may be throttled (CPU) or killed (memory).

### Why use them?

1. **Resource Guarantees**: Requests ensure your pod gets the minimum resources it needs to function
2. **Cluster Stability**: Limits prevent a single pod from consuming all resources on a node
3. **Fair Scheduling**: Helps Kubernetes distribute workloads evenly across nodes
4. **Cost Control**: In cloud environments, proper resource management can reduce costs

### Our Configuration

Both Flask and MongoDB pods are configured with:
- **Requests**: 200m CPU (0.2 cores), 250Mi memory
- **Limits**: 500m CPU (0.5 cores), 500Mi memory

This means:
- Each pod is guaranteed at least 0.2 CPU cores and 250MB memory
- Each pod cannot use more than 0.5 CPU cores and 500MB memory
- If a pod tries to use more than 500MB memory, it will be OOMKilled
- If a pod tries to use more than 0.5 CPU, it will be throttled

## Design Choices

### Why StatefulSet for MongoDB?

I chose StatefulSet over Deployment for MongoDB because:
- StatefulSet provides stable network identifiers (pod names)
- StatefulSet ensures ordered deployment and scaling
- Better suited for stateful applications like databases
- Persistent volume handling is more predictable

Alternative considered: Deployment with PVC - but this doesn't guarantee stable pod identity which can cause issues with database replication if we scale MongoDB later.

### Why ClusterIP for MongoDB Service?

MongoDB should not be accessible from outside the cluster for security reasons. ClusterIP:
- Only exposes the service within the cluster
- Prevents external access to the database
- Flask can still connect using the service name

Alternative considered: NodePort - rejected because it would expose MongoDB externally which is a security risk.

### Why NodePort for Flask Service?

We need to access Flask from our local machine. NodePort:
- Exposes the service on each node's IP at a static port
- Easy to use with Minikube
- Simple for development/testing

Alternative considered: LoadBalancer - this would work but requires a cloud provider or metallb in Minikube, adds complexity for a local setup.

### Why hostPath for Persistent Volume?

For Minikube/local development, hostPath is simple and works out of the box:
- No need for external storage provisioners
- Data persists on the node's filesystem

Alternative considered: Dynamic provisioning with storage class - better for production but adds complexity for local testing.

### MongoDB Authentication

Enabled authentication using environment variables:
- `MONGO_INITDB_ROOT_USERNAME` and `MONGO_INITDB_ROOT_PASSWORD` create the root user
- Credentials stored in Kubernetes Secret (base64 encoded)
- Flask connects with these credentials via the connection string

## Testing Autoscaling

### How to Test HPA

1. First, check current HPA status:
```bash
kubectl get hpa
```

2. Generate load to trigger autoscaling:
```bash
# Run this in a separate terminal
kubectl run -i --tty load-generator --rm --image=busybox --restart=Never -- /bin/sh -c "while sleep 0.01; do wget -q -O- http://flask-service:5000/; done"
```

3. Watch the HPA in another terminal:
```bash
kubectl get hpa flask-app-hpa --watch
```

4. Watch pods scaling:
```bash
kubectl get pods -w
```

### Expected Results

When CPU usage exceeds 70%:
- HPA detects high CPU utilization
- New pods are created (up to 5 maximum)
- Load gets distributed across pods
- Once load decreases, pods scale back down to 2 (minimum)

### Testing Database Interactions

```bash
# Insert multiple records
for i in {1..10}; do
  curl -X POST -H "Content-Type: application/json" -d "{\"id\":$i,\"data\":\"test$i\"}" http://<minikube-ip>:30000/data
done

# Verify all records
curl http://<minikube-ip>:30000/data
```

### Verifying Persistence

```bash
# Delete the MongoDB pod
kubectl delete pod mongodb-0

# Wait for it to restart
kubectl wait --for=condition=ready pod -l app=mongodb --timeout=60s

# Check if data persists
curl http://<minikube-ip>:30000/data
```

Data should still be there because of the PersistentVolume.

## Cleanup

```bash
kubectl delete -f k8s/
minikube stop
```

## Troubleshooting

### Check pod status
```bash
kubectl get pods
kubectl describe pod <pod-name>
```

### Check logs
```bash
kubectl logs <pod-name>
```

### MongoDB connection issues
```bash
# Exec into Flask pod to test connectivity
kubectl exec -it <flask-pod-name> -- /bin/sh
# Then try: ping mongodb-service
```

### HPA not scaling
Make sure metrics-server is enabled:
```bash
minikube addons enable metrics-server
kubectl top pods
```
