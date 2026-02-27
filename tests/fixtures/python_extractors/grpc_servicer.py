import product_catalog_pb2_grpc


class ProductCatalogServicer(product_catalog_pb2_grpc.ProductCatalogServiceServicer):
    def ListProducts(self, request, context):
        pass

    def GetProduct(self, request, context):
        pass

    def SearchProducts(self, request, context):
        pass
