package main

import (
	"io"
	"log"
	"net/http"

	"github.com/gin-gonic/gin"
)

func main() {
	r := gin.Default()

	r.GET("/users", func(c *gin.Context) {
		log.Println("Handling get users")
		c.JSON(200, gin.H{"users": []string{"alice", "bob"}})
	})

	r.GET("/users/:id/auth", func(c *gin.Context) {
		log.Println("Checking auth for user")
		resp, _ := http.Get("http://auth-service:8082/validate")
		defer resp.Body.Close()
		body, _ := io.ReadAll(resp.Body)
		c.Data(200, "application/json", body)
	})

	r.Run(":8080")
}
