package main

import (
	"context"

	pb "github.com/GoogleCloudPlatform/microservices-demo/src/frontend/genproto"
)

type frontendServer struct {
	productCatalogSvcConn *grpc.ClientConn
	currencySvcConn       *grpc.ClientConn
	cartSvcConn           *grpc.ClientConn
	shippingSvcConn       *grpc.ClientConn
	recommendationSvcConn *grpc.ClientConn
}

func (fe *frontendServer) getCurrencies(ctx context.Context) ([]string, error) {
	currs, err := pb.NewCurrencyServiceClient(fe.currencySvcConn).GetSupportedCurrencies(ctx, &pb.Empty{})
	if err != nil {
		return nil, err
	}
	return currs.GetCurrencyCodes(), nil
}

func (fe *frontendServer) getProducts(ctx context.Context) ([]*pb.Product, error) {
	resp, err := pb.NewProductCatalogServiceClient(fe.productCatalogSvcConn).ListProducts(ctx, &pb.Empty{})
	if err != nil {
		return nil, err
	}
	return resp.GetProducts(), nil
}

func (fe *frontendServer) getCart(ctx context.Context, userID string) ([]*pb.CartItem, error) {
	resp, err := pb.NewCartServiceClient(fe.cartSvcConn).GetCart(ctx, &pb.GetCartRequest{UserId: userID})
	if err != nil {
		return nil, err
	}
	return resp.GetItems(), nil
}

func (fe *frontendServer) getShippingQuote(ctx context.Context, items []*pb.CartItem) (*pb.Money, error) {
	quote, err := pb.NewShippingServiceClient(fe.shippingSvcConn).GetQuote(ctx, &pb.ShippingRequest{Items: items})
	if err != nil {
		return nil, err
	}
	return quote.GetCostUsd(), nil
}

func (fe *frontendServer) getRecommendations(ctx context.Context, productIDs []string) ([]string, error) {
	resp, err := pb.NewRecommendationServiceClient(fe.recommendationSvcConn).ListRecommendations(ctx, &pb.ListRecommendationsRequest{
		ProductIds: productIDs,
	})
	if err != nil {
		return nil, err
	}
	return resp.GetProductIds(), nil
}
