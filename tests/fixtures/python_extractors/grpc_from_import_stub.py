from demo_pb2_grpc import ProductCatalogServiceStub
import grpc

channel = grpc.insecure_channel("localhost:50051")
stub = ProductCatalogServiceStub(channel)

response = stub.ListProducts(request)
response = stub.GetProduct(request)
