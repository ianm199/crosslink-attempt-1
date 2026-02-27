import grpc
import product_catalog_pb2_grpc
import product_catalog_pb2

channel = grpc.insecure_channel("localhost:50051")
stub = product_catalog_pb2_grpc.ProductCatalogServiceStub(channel)

response = stub.ListProducts(product_catalog_pb2.Empty())
response = stub.GetProduct(product_catalog_pb2.GetProductRequest(id=42))
