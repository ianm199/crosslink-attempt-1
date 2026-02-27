import grpc
import demo_pb2
import demo_pb2_grpc


class RecommendationService(demo_pb2_grpc.RecommendationServiceServicer):
    def ListRecommendations(self, request, context):
        cat_response = product_catalog_stub.ListProducts(demo_pb2.Empty())
        return cat_response


if __name__ == "__main__":
    channel = grpc.insecure_channel("productcatalogservice:3550")
    product_catalog_stub = demo_pb2_grpc.ProductCatalogServiceStub(channel)
