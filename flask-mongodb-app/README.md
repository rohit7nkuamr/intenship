# Flask + MongoDB on Kubernetes

This is my implementation of deploying a Flask app with MongoDB on Kubernetes using Minikube. I'll walk through how I set everything up and some issues I ran into along the way.

## What's in here

```
flask-mongodb-app/
├── app.py                 # the flask app
├── requirements.txt       # python deps
├── Dockerfile            
├── README.md             
└── k8s/                  # all the k8s yaml files
    ├── mongodb-secret.yaml
    ├── mongodb-pv-pvc.yaml
    ├── mongodb-statefulset.yaml
    ├── mongodb-service.yaml
    ├── flask-deployment.yaml
    ├── flask-service.yaml
    └── flask-hpa.yaml
```

## Prerequisites

You'll need:
- Docker 
- Minikube
- kubectl

## Why I Used a Virtual Environment (Cookie Point)

Before jumping into k8s stuff, I set up the local dev environment using `python -m venv venv`. 

Virtual environments are super important because they isolate your project dependencies. Without one, you might install Flask 2.0 for this project and break another project that needs Flask 1.x. I've had this happen before where pip upgraded something globally and suddenly my other projects stopped working. It's basically "dependency hell" and venv prevents that.

## Building the Docker Image

Since I'm using Minikube, I built the image directly inside Minikube's Docker environment. This way I don't have to push to a registry:

```bash
# this points your shell to minikube's docker
eval $(minikube docker-env)

# build it
docker build -t flask-mongodb-app:latest .
```

If you want to push to Docker Hub instead:

```bash
docker tag flask-mongodb-app:latest yourusername/flask-mongodb-app:latest
docker login
docker push yourusername/flask-mongodb-app:latest
```

Just remember to update the image name in `flask-deployment.yaml` and remove `imagePullPolicy: Never` if you go that route.

## Deployment Steps

### 1. Start Minikube

```bash
minikube start
```

### 2. Enable Metrics Server

```bash
minikube addons enable metrics-server
```

This is needed for HPA to work - I forgot this initially and spent way too long wondering why my autoscaler was showing `<unknown>` for CPU metrics.

### 3. Build the Image

```bash
eval $(minikube docker-env)
docker build -t flask-mongodb-app:latest .
```

### 4. Deploy Everything

Order matters here - mongo needs the secret first:

```bash
kubectl apply -f k8s/mongodb-secret.yaml
kubectl apply -f k8s/mongodb-pv-pvc.yaml
kubectl apply -f k8s/mongodb-statefulset.yaml
kubectl apply -f k8s/mongodb-service.yaml

# wait for mongo to be ready before deploying flask
kubectl wait --for=condition=ready pod -l app=mongodb --timeout=120s

kubectl apply -f k8s/flask-deployment.yaml
kubectl apply -f k8s/flask-service.yaml
kubectl apply -f k8s/flask-hpa.yaml
```

### 5. Access the App

```bash
minikube service flask-service --url
```

Or if that gives you trouble (it does on Windows with Docker driver), use port forwarding:

```bash
kubectl port-forward service/flask-service 5000:5000
```

Then just go to http://localhost:5000

## Testing

Quick tests to make sure everything works:

```bash
# should return welcome message with timestamp
curl http://localhost:5000/

# insert some data
curl -X POST -H "Content-Type: application/json" -d '{"name":"test","value":"123"}' http://localhost:5000/data

# get it back
curl http://localhost:5000/data
```

## How DNS Works in the Cluster

This took me a bit to understand so I'll try to explain it simply.

Kubernetes runs CoreDNS which automatically creates DNS entries for every Service. So when I create `mongodb-service`, the cluster knows that name and can resolve it to an IP.

In my Flask deployment, the connection string is:
```
mongodb://admin:password123@mongodb-service:27017/?authSource=admin
```

The `mongodb-service` part is just a hostname. When the Flask pod tries to connect, here's what happens:

1. Flask asks "what's the IP for mongodb-service?"
2. CoreDNS responds with the ClusterIP of the mongodb service
3. Traffic goes to that IP, which routes to the actual MongoDB pod

The cool thing is my app doesn't need to know the actual pod IP - if MongoDB restarts and gets a new IP, the service handles it. The full DNS name would be `mongodb-service.default.svc.cluster.local` but since everything's in the same namespace, I can just use `mongodb-service`.

```
Flask Pod -> DNS lookup -> CoreDNS -> ClusterIP -> MongoDB Pod
```

## Resource Requests and Limits

Took me a while to understand the difference between these two:

**Requests** = minimum resources the pod needs. Kubernetes uses this when deciding which node to schedule the pod on. It won't put a pod on a node that can't meet the request.

**Limits** = maximum resources the pod can use. Go over the memory limit and your pod gets killed (OOMKilled). Go over CPU and you just get throttled.

### Why bother?

Without these, one misbehaving pod could eat up all the resources on a node and crash everything else. Requests guarantee your pod gets what it needs, limits prevent it from being greedy.

### What I configured

For both Flask and MongoDB:
- Requests: 200m CPU, 250Mi memory
- Limits: 500m CPU, 500Mi memory

So each pod is guaranteed 0.2 CPU cores and 250MB RAM, but can burst up to 0.5 cores and 500MB if available. These are the sample values from the assignment - in production you'd tune these based on actual usage.

## Design Choices

Here's my reasoning for some of the decisions I made:

### StatefulSet for MongoDB

I went with StatefulSet instead of a regular Deployment. Databases need stable identities - if you use a Deployment and the pod restarts, it might get a different name. StatefulSet guarantees `mongodb-0` stays `mongodb-0`. Also makes volume handling cleaner.

I considered just using a Deployment with a PVC attached, but read that StatefulSet is the standard approach for databases in k8s.

### ClusterIP for MongoDB

No reason for MongoDB to be exposed outside the cluster. ClusterIP means only pods inside can reach it. I thought about NodePort but that would let anyone hit the database from outside - bad idea.

### NodePort for Flask

I needed to access Flask from my browser, so it had to be exposed somehow. NodePort was the simplest option for Minikube. I could've used LoadBalancer but that needs extra setup (metallb) on Minikube and felt like overkill.

### hostPath for the PV

For local dev with Minikube, hostPath just works. The data sits on the node's filesystem at `/data/mongodb`. In a real cluster you'd use something like AWS EBS or a proper storage class, but hostPath is fine for testing.

### MongoDB Auth

MongoDB auth is enabled through env vars `MONGO_INITDB_ROOT_USERNAME` and `MONGO_INITDB_ROOT_PASSWORD`. These come from a Kubernetes Secret. The Flask app has the credentials in its connection string.

## Testing Autoscaling (Cookie Point)

This was actually pretty cool to see in action.

### How I tested it

First I checked the HPA was working:
```bash
kubectl get hpa
```

Output showed `cpu: 0%/70%` with 2 replicas - good starting point.

Then I ran a load generator to spam requests:
```bash
kubectl run -i --tty load-generator --rm --image=busybox --restart=Never -- /bin/sh -c "while sleep 0.01; do wget -q -O- http://flask-service:5000/; done"
```

In another terminal I watched the HPA:
```bash
kubectl get hpa flask-app-hpa --watch
```

### What I saw

After about a minute of load, the CPU usage jumped to around 85%. Then I saw the replicas go from 2 to 3, then to 4. The HPA was doing its job - scaling up because CPU was over 70%.

When I killed the load generator (Ctrl+C), the CPU dropped back down. After a few minutes the pods scaled back to 2. There's a cooldown period so it doesn't scale down immediately.

### Testing Persistence

I wanted to make sure data actually survives a MongoDB restart:

```bash
# insert some data first
curl -X POST -H "Content-Type: application/json" -d '{"test":"persistence"}' http://localhost:5000/data

# kill the mongo pod
kubectl delete pod mongodb-0

# wait for it to come back
kubectl wait --for=condition=ready pod -l app=mongodb --timeout=60s

# check if data is still there
curl http://localhost:5000/data
```

Data was still there - the PV/PVC setup works.

## Challenges I Ran Into

A few things tripped me up during this project:

### 1. HPA showing \<unknown\> for CPU

This drove me crazy for a while. The HPA kept showing `<unknown>/70%` instead of actual CPU usage. Turns out I forgot to enable metrics-server in Minikube. Fixed it with:
```bash
minikube addons enable metrics-server
```
Had to wait a minute or two for it to start collecting metrics.

### 2. MongoDB pod stuck in Pending

At first my MongoDB pod wouldn't start - stuck in Pending. Running `kubectl describe pod mongodb-0` showed it couldn't find a PV. I had created the PVC but forgot to create the PV first. Order matters.

### 3. Flask couldn't connect to MongoDB

Got connection refused errors initially. Two issues:
1. I hadn't added `?authSource=admin` to the connection string
2. The MongoDB pod wasn't fully ready when Flask started

Fixed the second one by adding a `kubectl wait` before deploying Flask.

### 4. Windows + Minikube weirdness

`minikube service flask-service --url` didn't work properly on Windows with Docker driver. Had to use `kubectl port-forward` instead. Not a big deal but took some googling.

## Cleanup

```bash
kubectl delete -f k8s/
minikube stop
```

## Troubleshooting

Some useful commands when things go wrong:

```bash
# check what's running
kubectl get pods

# why isn't my pod starting?
kubectl describe pod <pod-name>

# what's the app logging?
kubectl logs <pod-name>

# get inside a pod to debug
kubectl exec -it <pod-name> -- /bin/sh
```

If HPA shows \<unknown\>, make sure metrics-server is enabled and give it a minute to collect data.
