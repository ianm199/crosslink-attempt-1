import grpc
import demo_pb2_grpc


class CatalogClient:
    def __init__(self):
        channel = grpc.insecure_channel("localhost:50051")
        self.stub = demo_pb2_grpc.ProductCatalogServiceStub(channel)

    def list_all(self):
        return self.stub.ListProducts(request)

    def get_one(self, product_id):
        return self.stub.GetProduct(request)
